// Copyright Epic Games, Inc. All Rights Reserved.

#include "AuroraSky/AuroraSkySubsystem.h"

#include "AuroraSky/AuroraSkyDome.h"
#include "AuroraSky/AuroraSkyShaderDispatch.h"
#include "Animation/AnimInstance.h"
#include "Animation/AnimMontage.h"
#include "Animation/AnimSequence.h"
#include "Camera/PlayerCameraManager.h"
#include "Components/DirectionalLightComponent.h"
#include "Components/ExponentialHeightFogComponent.h"
#include "Components/SceneCaptureComponentCube.h"
#include "Components/SkyAtmosphereComponent.h"
#include "Components/VolumetricCloudComponent.h"
#include "Components/SkyLightComponent.h"
#include "Engine/DirectionalLight.h"
#include "Engine/ExponentialHeightFog.h"
#include "Engine/Scene.h"
#include "Engine/SceneCaptureCube.h"
#include "Engine/SkyLight.h"
#include "Engine/StaticMeshActor.h"
#include "Engine/TextureRenderTargetCube.h"
#include "Engine/World.h"
#include "EngineUtils.h"
#include "GameFramework/Pawn.h"
#include "GameFramework/PlayerController.h"
#include "HAL/IConsoleManager.h"
#include "InputKeyEventArgs.h"
#include "Materials/MaterialInstanceDynamic.h"
#include "RHI.h"
#include "RenderingThread.h"
#include "TextureResource.h"
#include "UE_ArtEffect_StarSky.h"

namespace
{
	/** Cube 分辨率硬上限，避免把 Details 面板里的值调到显存爆掉 */
	constexpr int32 GSkyCubeResolutionMax = 2048;
	constexpr int32 GSkyCubeResolutionMin = 32;

	/**
	 * 原生天空捕获时连续渲染多少帧。
	 *
	 * 体积云是半分辨率 + 时间重投影累积出来的，cube 捕获的 6 个面各自需要历史帧才能收敛；
	 * 只渲一帧的话云会被拖成竖条纹。20 帧 ≈ 0.33 s，玩家感知不到（屏幕上一直是原生天空）。
	 */
	constexpr int32 GNativeSkyAccumFrames = 20;

	/**
	 * 调试用：触发过渡。
	 *
	 * 必须带 World：编辑器里跑 PIE 时 GetWorldContexts() 里同时有编辑器世界和 PIE 世界，
	 * 取第一个会打到编辑器世界的子系统上（那样什么都不会发生）。
	 */
	FAutoConsoleCommandWithWorldAndArgs GAuroraSkyStartTransitionCmd(
		TEXT("AuroraSky.StartTransition"),
		TEXT("开始「UE 默认天空 → 星空」的过渡"),
		FConsoleCommandWithWorldAndArgsDelegate::CreateStatic([](const TArray<FString>& Args, UWorld* World)
		{
			if (UAuroraSkySubsystem* Subsystem = UAuroraSkySubsystem::Get(World))
			{
				Subsystem->StartSkyTransition();
			}
		}));

	/**
	 * 调试用：向 PlayerController 注入一次真实的 R 按键事件。
	 *
	 * 和 AuroraSky.SimulateR 的区别：这条走的是引擎真正的输入管线
	 * （InputKey -> UPlayerInput -> WasInputKeyJustPressed），所以能验证
	 * 「玩家按 R」那一段代码本身是否成立，只是不需要窗口焦点。
	 */
	FAutoConsoleCommandWithWorldAndArgs GAuroraSkyInjectRCmd(
		TEXT("AuroraSky.InjectR"),
		TEXT("向 PlayerController 注入一次 R 按键事件，验证 WasInputKeyJustPressed 链路"),
		FConsoleCommandWithWorldAndArgsDelegate::CreateStatic([](const TArray<FString>& Args, UWorld* World)
		{
			UWorld* TargetWorld = World ? World : (GEngine ? GEngine->GetWorldFromContextObject(nullptr, EGetWorldErrorMode::ReturnNull) : nullptr);
			APlayerController* PC = TargetWorld ? TargetWorld->GetFirstPlayerController() : nullptr;
			if (!PC)
			{
				UE_LOG(LogUE_ArtEffect_StarSky, Warning, TEXT("[AuroraSky] InjectR: no PlayerController in '%s'."), *GetNameSafe(TargetWorld));
				return;
			}
			PC->InputKey(FInputKeyEventArgs::CreateSimulated(EKeys::R, IE_Pressed, 1.0f));
			UE_LOG(LogUE_ArtEffect_StarSky, Log, TEXT("[AuroraSky] InjectR: sent R key press to '%s'."), *PC->GetName());
		}));

	/** 调试用：模拟按下 R（验证「按 R 开始过渡」这条链路，不需要窗口焦点） */
	FAutoConsoleCommandWithWorldAndArgs GAuroraSkySimulateRCmd(
		TEXT("AuroraSky.SimulateR"),
		TEXT("模拟按下 R，验证按键触发的过渡链路"),
		FConsoleCommandWithWorldAndArgsDelegate::CreateStatic([](const TArray<FString>& Args, UWorld* World)
		{
			if (UAuroraSkySubsystem* Subsystem = UAuroraSkySubsystem::Get(World))
			{
				Subsystem->RequestSimulatedR();
			}
		}));

	/**
	 * 调试用：向 PlayerController 注入任意按键（按下/抬起），用来做"能不能走"这类自测。
	 * 用法：AuroraSky.InjectKey W down    /    AuroraSky.InjectKey W up
	 */
	FAutoConsoleCommandWithWorldAndArgs GAuroraSkyInjectKeyCmd(
		TEXT("AuroraSky.InjectKey"),
		TEXT("AuroraSky.InjectKey <KeyName> <down|up>"),
		FConsoleCommandWithWorldAndArgsDelegate::CreateStatic([](const TArray<FString>& Args, UWorld* World)
		{
			if (Args.Num() < 2 || !World)
			{
				return;
			}
			APlayerController* PC = World->GetFirstPlayerController();
			if (!PC)
			{
				UE_LOG(LogUE_ArtEffect_StarSky, Warning, TEXT("[AuroraSky] InjectKey: 没有 PlayerController。"));
				return;
			}
			const FKey Key(*Args[0]);
			const bool bDown = Args[1].ToLower() == TEXT("down");
			PC->InputKey(FInputKeyEventArgs::CreateSimulated(
				Key, bDown ? IE_Pressed : IE_Released, bDown ? 1.0f : 0.0f));
			UE_LOG(LogUE_ArtEffect_StarSky, Log,
				TEXT("[AuroraSky] InjectKey: %s %s"), *Args[0], bDown ? TEXT("down") : TEXT("up"));
		}));

	/** 调试用：冻结/解冻过渡进度（配合 AuroraSky.SetReveal 观察固定进度下的形状） */
	FAutoConsoleCommandWithWorldAndArgs GAuroraSkyFreezeCmd(
		TEXT("AuroraSky.Freeze"),
		TEXT("AuroraSky.Freeze <1|0>：冻结/解冻过渡进度"),
		FConsoleCommandWithWorldAndArgsDelegate::CreateStatic([](const TArray<FString>& Args, UWorld* World)
		{
			if (Args.Num() < 1) { return; }
			if (UAuroraSkySubsystem* Subsystem = UAuroraSkySubsystem::Get(World))
			{
				Subsystem->SetProgressFrozen(Args[0] != TEXT("0"));
			}
		}));

	/** 调试用：运行时改「缝」的倾斜角（度）。正负号决定斜向哪一边。 */
	FAutoConsoleCommandWithWorldAndArgs GAuroraSkyTiltCmd(
		TEXT("AuroraSky.Tilt"),
		TEXT("AuroraSky.Tilt <deg>：改缝的倾斜角，例如 60 / -60"),
		FConsoleCommandWithWorldAndArgsDelegate::CreateStatic([](const TArray<FString>& Args, UWorld* World)
		{
			if (Args.Num() < 1) { return; }
			if (UAuroraSkySubsystem* Subsystem = UAuroraSkySubsystem::Get(World))
			{
				Subsystem->SetAxisTiltOverride(FCString::Atof(*Args[0]));
			}
		}));

	/** 调试用：运行时反复装上/卸下刀，用来二分"歪"是不是刀造成的 */
	FAutoConsoleCommandWithWorldAndArgs GAuroraSkyKatanaToggleCmd(
		TEXT("AuroraSky.KatanaToggle"),
		TEXT("AuroraSky.KatanaToggle：装上/卸下刀（卸下后所有症状应立即消失）"),
		FConsoleCommandWithWorldAndArgsDelegate::CreateStatic([](const TArray<FString>& Args, UWorld* World)
		{
			if (UAuroraSkySubsystem* Subsystem = UAuroraSkySubsystem::Get(World))
			{
				Subsystem->UnequipKatana();
			}
		}));

	/** 调试用：实时改刀的握持偏移/旋转（PIE 里用，试好之后填进 Details 面板） */
	FAutoConsoleCommandWithWorldAndArgs GAuroraSkyKatanaCmd(
		TEXT("AuroraSky.Katana"),
		TEXT("AuroraSky.Katana <Pitch> <Yaw> <Roll> [X Y Z]：实时改刀的相对旋转/位移"),
		FConsoleCommandWithWorldAndArgsDelegate::CreateStatic([](const TArray<FString>& Args, UWorld* World)
		{
			if (Args.Num() < 3)
			{
				UE_LOG(LogUE_ArtEffect_StarSky, Warning,
					TEXT("[AuroraSky] 用法：AuroraSky.Katana <Pitch> <Yaw> <Roll> [X Y Z]"));
				return;
			}
			const FRotator Rot(FCString::Atof(*Args[0]), FCString::Atof(*Args[1]), FCString::Atof(*Args[2]));
			FVector Loc = FVector::ZeroVector;
			if (Args.Num() >= 6)
			{
				Loc = FVector(FCString::Atof(*Args[3]), FCString::Atof(*Args[4]), FCString::Atof(*Args[5]));
			}
			if (UAuroraSkySubsystem* Subsystem = UAuroraSkySubsystem::Get(World))
			{
				Subsystem->SetKatanaAdjust(Loc, Rot);
			}
		}));

	/** 调试用：把当前过渡状态打进日志（Python/GUI 都读不到子系统时用它） */
	FAutoConsoleCommandWithWorldAndArgs GAuroraSkyStatusCmd(
		TEXT("AuroraSky.Status"),
		TEXT("把当前「默认天空 -> 星空」过渡状态打进日志"),
		FConsoleCommandWithWorldAndArgsDelegate::CreateStatic([](const TArray<FString>& Args, UWorld* World)
		{
			if (UAuroraSkySubsystem* Subsystem = UAuroraSkySubsystem::Get(World))
			{
				UE_LOG(LogUE_ArtEffect_StarSky, Log,
					TEXT("[AuroraSky] status: captured=%d phase=%d raw=%.3f energy=%.3f angle=%.2f deg centre=(%.3f, %.3f, %.3f)%s"),
					Subsystem->IsDefaultSkyCaptured() ? 1 : 0,
					static_cast<int32>(Subsystem->GetSkyPhase()),
					Subsystem->GetRawProgress(),
					Subsystem->GetStarReveal(),
					Subsystem->GetRevealAngleDegrees(),
					Subsystem->GetRevealCenterDirection().X,
					Subsystem->GetRevealCenterDirection().Y,
					Subsystem->GetRevealCenterDirection().Z,
					*Subsystem->DescribeLights());
			}
			else
			{
				UE_LOG(LogUE_ArtEffect_StarSky, Warning, TEXT("[AuroraSky] status: no subsystem for this world."));
			}
		}));

	/** 调试用：直接把擦除进度设成固定值（0=默认天空，1=星空） */
	FAutoConsoleCommandWithWorldAndArgs GAuroraSkySetRevealCmd(
		TEXT("AuroraSky.SetReveal"),
		TEXT("AuroraSky.SetReveal <0..1>：直接把擦除进度设成固定值"),
		FConsoleCommandWithWorldAndArgsDelegate::CreateStatic([](const TArray<FString>& Args, UWorld* World)
		{
			if (Args.Num() < 1)
			{
				return;
			}
			const float Value = FCString::Atof(*Args[0]);
			if (UAuroraSkySubsystem* Subsystem = UAuroraSkySubsystem::Get(World))
			{
				Subsystem->SetStarReveal(Value);
			}
		}));
}

// ---------------------------------------------------------------------------
// USubsystem
// ---------------------------------------------------------------------------

void UAuroraSkySubsystem::Initialize(FSubsystemCollectionBase& Collection)
{
	Super::Initialize(Collection);

	UE_LOG(LogUE_ArtEffect_StarSky, Log, TEXT("[AuroraSky] Subsystem ready for world '%s'."), *GetNameSafe(GetWorld()));
}

void UAuroraSkySubsystem::Deinitialize()
{
	ReleaseRenderTarget();
	CachedDome = nullptr;
	LastBoundTexture.Reset();
	LastBoundMID.Reset();

	Super::Deinitialize();
}

// ---------------------------------------------------------------------------
// FTickableGameObject
// ---------------------------------------------------------------------------

TStatId UAuroraSkySubsystem::GetStatId() const
{
	RETURN_QUICK_DECLARE_CYCLE_STAT(UAuroraSkySubsystem, STATGROUP_Tickables);
}

void UAuroraSkySubsystem::Tick(float DeltaTime)
{
	UWorld* World = GetWorld();
	if (!World || World->IsNetMode(NM_DedicatedServer))
	{
		return;
	}

	ResolveDome();

	if (!CachedDome)
	{
		// 编辑器里还没有摆穹顶时，什么都不用算
		return;
	}

	const FAuroraSkySettings Settings = GetActiveSettings();

	SkyTime += DeltaTime * Settings.SkyTimeScale;

	EnsureRenderTarget(Settings.CubeResolution);
	EnsureDefaultSkyRenderTarget(Settings.Transition.DefaultSkyResolution);
	if (!SkyCubeRT || !DefaultSkyRT)
	{
		return;
	}

	BindCubeToDome(Settings);

	// ---- 过渡：进 Play 初始化 / 相机朝向 / 时间线 / 默认天空捕获 ----
	const bool bGameWorld = World->IsGameWorld();
	if (bGameWorld && !bInitializedForPlay)
	{
		bInitializedForPlay = true;
		ResolveLightActors(Settings);

		// 先把灯光/雾切到「默认白天」——临时大气/体积云就是靠这些值渲出来的，
		// 顺序反了会看到夜里的天空。
		SkyPhase = EStarSkyPhase::Default;
		SetStarReveal(0.0f);
		ApplySkyBlend(0.0f);

		// 默认阶段让 UE 原生天空**真渲染**（SkyAtmosphere + 体积云），穹顶先藏起来。
		// 这样玩家看到的云是会动的、真的大气，而不是一张贴图。
		SpawnNativeSky(Settings);

		if (Settings.Transition.bPlayAttackOnR)
		{
			EnsureAttackRetargetCompatible(Settings);
		}

		UE_LOG(LogUE_ArtEffect_StarSky, Log,
			TEXT("[AuroraSky] Play initialised: native UE sky (atmosphere + volumetric clouds) shown, press R to transition (%.1f s)."),
			Settings.Transition.Duration);
	}

	if (bGameWorld)
	{
		// 「按 R 开始过渡」。bPendingSimulatedR 只给 AuroraSky.SimulateR 用，
		// 走的是同一个 StartSkyTransition()，方便自动化验证。
		bool bTrigger = false;
		bool bByKey = false;
		if (APlayerController* PC = World->GetFirstPlayerController())
		{
			if (PC->WasInputKeyJustPressed(EKeys::R))
			{
				bTrigger = true;
				bByKey = true;
			}
		}
		if (bPendingSimulatedR)
		{
			bPendingSimulatedR = false;
			bTrigger = true;
		}
		if (bTrigger)
		{
			UE_LOG(LogUE_ArtEffect_StarSky, Log,
				TEXT("[AuroraSky] Trigger source: %s"), bByKey ? TEXT("R key") : TEXT("simulated"));

			if (Settings.Transition.bPlayAttackOnR)
			{
				// 新行为：先拔刀砍一刀，动画走到「倒数第 5 帧」时才让天空开始变
				PlayAttackAndScheduleSky(Settings);
			}
			else
			{
				StartSkyTransition();
			}
		}

		// 刀/出招这条链路默认关闭（bPlayAttackOnR = false）：
		// 关着的时候**完全不 spawn 刀、完全不碰 AnimBlueprint**，保证 locomotion 不受影响。
		if (Settings.Transition.bPlayAttackOnR)
		{
			EquipKatana(Settings);
			UpdateAttackTimeline(DeltaTime, Settings);
		}

		UpdateSkyTransition(DeltaTime, Settings);
		StepDefaultSkyCapture();
	}

	UpdateDomeVisibility();

	// 节流：按 UpdateFrequency 决定这一帧要不要烘
	TimeUntilNextBake -= DeltaTime;
	if (!bNeedsBake && TimeUntilNextBake > 0.0f)
	{
		return;
	}

	bNeedsBake = false;
	TimeUntilNextBake = 1.0f / FMath::Max(Settings.UpdateFrequency, 0.1f);

	DispatchBake(SkyTime + Settings.SkyTimeOffset);
}

// ---------------------------------------------------------------------------
// 公共接口
// ---------------------------------------------------------------------------

UAuroraSkySubsystem* UAuroraSkySubsystem::Get(const UWorld* World)
{
	return World ? World->GetSubsystem<UAuroraSkySubsystem>() : nullptr;
}

void UAuroraSkySubsystem::SetSkyEnabled(bool bInEnabled)
{
	if (bSkyEnabled == bInEnabled)
	{
		return;
	}

	bSkyEnabled = bInEnabled;

	UE_LOG(LogUE_ArtEffect_StarSky, Log, TEXT("[AuroraSky] Sky %s."), bSkyEnabled ? TEXT("enabled") : TEXT("disabled"));
}

void UAuroraSkySubsystem::BakeNow()
{
	ResolveDome();
	if (!CachedDome)
	{
		return;
	}

	const FAuroraSkySettings Settings = GetActiveSettings();
	EnsureRenderTarget(Settings.CubeResolution);
	if (!SkyCubeRT)
	{
		return;
	}

	BindCubeToDome(Settings);
	DispatchBake(SkyTime + Settings.SkyTimeOffset);

	bNeedsBake = false;
	TimeUntilNextBake = 1.0f / FMath::Max(Settings.UpdateFrequency, 0.1f);
}

// ---------------------------------------------------------------------------
// 内部
// ---------------------------------------------------------------------------

void UAuroraSkySubsystem::ResolveDome()
{
	if (IsValid(CachedDome))
	{
		return;
	}

	CachedDome = nullptr;

	UWorld* World = GetWorld();
	if (!World)
	{
		return;
	}

	for (TActorIterator<AAuroraSkyDome> It(World); It; ++It)
	{
		CachedDome = *It;
		return;
	}

	// 关卡的穹顶被删了也要能跑：游戏世界里自动补一个
	if (World->IsGameWorld())
	{
		const FAuroraSkySettings Defaults;
		if (Defaults.bAutoSpawnDome)
		{
			FActorSpawnParameters SpawnParams;
			SpawnParams.SpawnCollisionHandlingOverride = ESpawnActorCollisionHandlingMethod::AlwaysSpawn;

			CachedDome = World->SpawnActor<AAuroraSkyDome>(FVector::ZeroVector, FRotator::ZeroRotator, SpawnParams);
			UE_LOG(LogUE_ArtEffect_StarSky, Log, TEXT("[AuroraSky] No AAuroraSkyDome found, spawned a default dome."));
		}
	}
}

FAuroraSkySettings UAuroraSkySubsystem::GetActiveSettings() const
{
	if (CachedDome)
	{
		return CachedDome->SkySettings;
	}
	return FAuroraSkySettings();
}

void UAuroraSkySubsystem::ReleaseRenderTarget()
{
	if (SkyCubeRT)
	{
		SkyCubeRT->ReleaseResource();
		SkyCubeRT = nullptr;
	}
	if (DefaultSkyRT)
	{
		DefaultSkyRT->ReleaseResource();
		DefaultSkyRT = nullptr;
	}
	CubeResolution = 0;
	DefaultSkyCubeResolution = 0;
	bDefaultSkyCaptured = false;
	LastBoundTexture.Reset();
	LastBoundMID.Reset();
	bLoggedNotReady = false;
	bNeedsBake = true;
}

void UAuroraSkySubsystem::EnsureRenderTarget(int32 Resolution)
{
	const int32 Clamped = FMath::Clamp(Resolution, GSkyCubeResolutionMin, GSkyCubeResolutionMax);
	if (CubeResolution == Clamped && SkyCubeRT)
	{
		return;
	}

	ReleaseRenderTarget();

	UTextureRenderTargetCube* RT = NewObject<UTextureRenderTargetCube>(this, NAME_None, RF_Transient);
	if (!RT)
	{
		UE_LOG(LogUE_ArtEffect_StarSky, Error, TEXT("[AuroraSky] Failed to create cube render target."));
		return;
	}

	RT->bHDR = true;
	// 必须在 Init() 之前设置：CreateResource() 会据此把 bCanCreateUAV 置 1，
	// RHI 侧才会带上 TexCreate_UAV 并生成 UnorderedAccessViewRHI
	RT->bSupportsUAV = true;
	RT->bAutoGenerateMips = false;
	RT->bForceLinearGamma = true;
	RT->ClearColor = FLinearColor::Black;
	RT->Filter = TF_Bilinear;
	RT->SRGB = 0;
	RT->NeverStream = true;
	RT->LODGroup = TEXTUREGROUP_World;

	RT->Init(Clamped, PF_FloatRGBA);
	// Init() 只是 UpdateResource()（延迟创建）；这里同步等资源建好，才能立刻拿 UAV
	RT->UpdateResourceImmediate(true);

	SkyCubeRT = RT;
	CubeResolution = Clamped;

	const double VramMB = (static_cast<double>(Clamped) * Clamped * 6 * 8) / (1024.0 * 1024.0);
	UE_LOG(LogUE_ArtEffect_StarSky, Log,
		TEXT("[AuroraSky] Created %dx%d PF_FloatRGBA cube render target (UAV), %.1f MB."),
		Clamped, Clamped, VramMB);
}

void UAuroraSkySubsystem::EnsureDefaultSkyRenderTarget(int32 Resolution)
{
	const uint32 Pow2 = FMath::RoundUpToPowerOfTwo(static_cast<uint32>(FMath::Max(Resolution, 64)));
	const int32 Clamped = FMath::Clamp(static_cast<int32>(Pow2), 64, 1024);
	if (DefaultSkyCubeResolution == Clamped && DefaultSkyRT)
	{
		return;
	}

	if (DefaultSkyRT)
	{
		DefaultSkyRT->ReleaseResource();
		DefaultSkyRT = nullptr;
	}
	bDefaultSkyCaptured = false;

	UTextureRenderTargetCube* RT = NewObject<UTextureRenderTargetCube>(this, NAME_None, RF_Transient);
	if (!RT)
	{
		UE_LOG(LogUE_ArtEffect_StarSky, Error, TEXT("[AuroraSky] Failed to create default sky cube render target."));
		return;
	}

	RT->bHDR = true;
	RT->bSupportsUAV = false;
	RT->bAutoGenerateMips = false;
	RT->bForceLinearGamma = true;
	RT->ClearColor = FLinearColor::Black;
	RT->Filter = TF_Bilinear;
	RT->SRGB = 0;
	RT->NeverStream = true;
	RT->LODGroup = TEXTUREGROUP_World;

	RT->Init(Clamped, PF_FloatRGBA);
	// bClearRenderTarget = true：保证在场景捕获之前它就是一张全黑的 cube
	RT->UpdateResourceImmediate(true);

	DefaultSkyRT = RT;
	DefaultSkyCubeResolution = Clamped;

	UE_LOG(LogUE_ArtEffect_StarSky, Log,
		TEXT("[AuroraSky] Created %dx%d default-sky cube render target, %.1f MB."),
		Clamped, Clamped, (static_cast<double>(Clamped) * Clamped * 6 * 8) / (1024.0 * 1024.0));
}

void UAuroraSkySubsystem::BindCubeToDome(const FAuroraSkySettings& Settings)
{
	if (!CachedDome || !SkyCubeRT)
	{
		return;
	}

	UMaterialInstanceDynamic* MID = CachedDome->GetSkyMaterialInstance();

	// 贴图参数会让 MID 重编 uniform expression，所以只在 RT 或 MID 变化时设一次。
	// 注意 MID 也可能被重建（改材质 / 改设置后重新生成），那时新 MID 上没有
	// AuroraSkyCube 参数，会退化成采默认黑 cube —— 天空直接变黑，所以必须重绑。
	if (LastBoundTexture.Get() != SkyCubeRT || LastBoundMID.Get() != MID)
	{
		CachedDome->BindSkyCubeTexture(SkyCubeRT);
		LastBoundTexture = SkyCubeRT;
		LastBoundMID = MID;
	}

	// 标量参数很便宜，每次对齐一次，调面板即时生效
	if (MID)
	{
		MID->SetScalarParameterValue(TEXT("SkyIntensity"), Settings.SkyIntensity);
	}
}

// ---------------------------------------------------------------------------
// 「默认天空 → 星空」过渡
// ---------------------------------------------------------------------------

void UAuroraSkySubsystem::StartSkyTransition()
{
	if (SkyPhase == EStarSkyPhase::Transitioning || SkyPhase == EStarSkyPhase::Star)
	{
		return;
	}

	SkyPhase = EStarSkyPhase::Transitioning;
	TransitionElapsed = 0.0f;
	StarReveal = 0.0f;
	RevealAngleDegrees = 0.0f;

	// 擦除中心 = 按下 R 那一刻「相机朝向」在水平面上的投影，然后固定在世界方位角上。
	// 这就是方案 B：之后转头看，边界不会跟着屏幕走。
	FVector Center = FVector::ZeroVector;
	if (UWorld* World = GetWorld())
	{
		if (APlayerController* PC = World->GetFirstPlayerController())
		{
			if (APlayerCameraManager* Camera = PC->PlayerCameraManager)
			{
				Center = FRotationMatrix(Camera->GetCameraRotation()).GetUnitAxis(EAxis::X);
			}
			else if (APawn* Pawn = PC->GetPawn())
			{
				Center = Pawn->GetActorForwardVector();
			}
		}
	}
	Center.Z = 0.0;
	Center = Center.GetSafeNormal();
	const FAuroraSkySettings Settings = GetActiveSettings();
	RevealCenterDir = Center.IsNearlyZero() ? FVector::ForwardVector : Center;
	// ★ 主轴水平偏转：负值 = 朝左（逆时针，从角色背后看）。
	//   只转 RevealCenter；shader 里的 axis / ref / Axis3 都是由它推导的，
	//   所以「主轴」「切面」「轴三」会一起转，无需分别处理。
	RevealCenterDir = FRotator(0.0f, Settings.Transition.RevealYawDegrees, 0.0f)
		.RotateVector(RevealCenterDir.GetSafeNormal());

	// 现在才拍这一张：原生天空（大气 + 体积云）从进 Play 起一直在真渲染，
	// 按 R 这一刻它是最新的，拍下来的就是玩家刚看到的那片天空 —— 切到穹顶不会有跳变。
	BeginDefaultSkyCapture(Settings);

	UE_LOG(LogUE_ArtEffect_StarSky, Log,
		TEXT("[AuroraSky] Transition started: native sky -> star sky over %.2f s, centre azimuth dir (%s)."),
		Settings.Transition.Duration, *RevealCenterDir.ToCompactString());
}

void UAuroraSkySubsystem::SetStarReveal(float InReveal)
{
	// 参数是**线性时间进度**（0..1），内部再分叉成「天空能量」和「灯光插值」两条曲线，
	// 这样调试命令和真实过渡的表现完全一致。
	RawProgress = FMath::Clamp(InReveal, 0.0f, 1.0f);
	StarReveal = ComputeSkyEnergy(RawProgress);
	RevealAngleDegrees = ComputeSweepAngleDegrees(StarReveal);
	ApplySkyBlend(FMath::SmoothStep(0.0f, 1.0f, RawProgress));
}

void UAuroraSkySubsystem::EnsureAttackRetargetCompatible(const FAuroraSkySettings& Settings)
{
#if WITH_EDITOR
	USkeletalMeshComponent* Mesh = ResolvePlayerMesh();
	USkeletalMesh* MannyMesh = Mesh ? Cast<USkeletalMesh>(Mesh->GetSkinnedAsset()) : nullptr;
	USkeleton* TargetSkeleton = MannyMesh ? MannyMesh->GetSkeleton() : nullptr;

	UAnimSequence* Attack = Settings.Transition.AttackAnimation.LoadSynchronous();
	USkeleton* SourceSkeleton = Attack ? Attack->GetSkeleton() : nullptr;

	if (!TargetSkeleton || !SourceSkeleton)
	{
		UE_LOG(LogUE_ArtEffect_StarSky, Warning,
			TEXT("[AuroraSky] Retarget: 拿不到目标/源骨架，招式可能播不了。"));
		return;
	}
	if (TargetSkeleton == SourceSkeleton)
	{
		return;
	}

	// ★ 已禁用：给共享骨架登记兼容会让 ABP 把 Manny 自己的 locomotion 动画也当成需要重定向，
	//   结果整个角色姿态被旋转（表现为"按 W 播前进动画但整体向左移"）。
	//   TargetSkeleton->AddCompatibleSkeleton(SourceSkeleton);

	// 只改内存里的对象，**不 Modify / 不 MarkPackageDirty / 不存盘**
	UE_LOG(LogUE_ArtEffect_StarSky, Log,
		TEXT("[AuroraSky] Retarget: '%s' 已在内存里登记兼容 '%s'（未写盘）。"),
		*TargetSkeleton->GetName(), *SourceSkeleton->GetName());
#endif
}

USkeletalMeshComponent* UAuroraSkySubsystem::ResolvePlayerMesh()
{
	if (USkeletalMeshComponent* Cached = PlayerMesh.Get())
	{
		return Cached;
	}

	UWorld* World = GetWorld();
	APlayerController* PC = World ? World->GetFirstPlayerController() : nullptr;
	APawn* Pawn = PC ? PC->GetPawn() : nullptr;
	USkeletalMeshComponent* Mesh = Pawn ? Pawn->FindComponentByClass<USkeletalMeshComponent>() : nullptr;
	if (Mesh)
	{
		PlayerMesh = Mesh;
	}
	return Mesh;
}

void UAuroraSkySubsystem::EquipKatana(const FAuroraSkySettings& Settings)
{
	const FAuroraSkyTransitionSettings& T = Settings.Transition;

	// 只在第一次尝试；卸下后不再自动重装，这样 AuroraSky.KatanaToggle 才能真正二分
	if (bKatanaAttempted)
	{
		return;
	}
	bKatanaAttempted = true;

	UStaticMesh* WeaponMesh = T.KatanaMesh.LoadSynchronous();
	USkeletalMeshComponent* Mesh = ResolvePlayerMesh();
	if (!WeaponMesh || !Mesh)
	{
		return;
	}

	// 已经装备过就只做跟随校验（刀是 attach 在插槽上的，会自己跟手）
	if (AActor* Existing = KatanaActor.Get())
	{
		return;
	}

	// 插槽不存在就别硬挂（否则会变成挂在 Actor 原点）
	if (!Mesh->DoesSocketExist(T.KatanaSocketName))
	{
		if (!bLoggedNotReady)
		{
			bLoggedNotReady = true;
			UE_LOG(LogUE_ArtEffect_StarSky, Warning,
				TEXT("[AuroraSky] Katana: 骨骼网格 '%s' 上没有插槽 '%s'。"),
				*GetNameSafe(Mesh->GetSkinnedAsset()), *T.KatanaSocketName.ToString());
		}
		return;
	}

	// 把插槽的世界位置和刀的相对变换打出来，朝向不对时一眼能看出是插槽还是偏移的问题
	{
		const FVector SocketWorld = Mesh->GetSocketLocation(T.KatanaSocketName);
		const FQuat SocketQuat = Mesh->GetSocketQuaternion(T.KatanaSocketName);
		UE_LOG(LogUE_ArtEffect_StarSky, Log,
			TEXT("[AuroraSky] Katana: 插槽 '%s' 世界位置=%s 世界旋转=%s"),
			*T.KatanaSocketName.ToString(),
			*SocketWorld.ToCompactString(),
			*SocketQuat.Rotator().ToCompactString());
	}

	UWorld* World = GetWorld();
	if (!World)
	{
		return;
	}

	FActorSpawnParameters SpawnParams;
	SpawnParams.Owner = Mesh->GetOwner();
	SpawnParams.SpawnCollisionHandlingOverride = ESpawnActorCollisionHandlingMethod::AlwaysSpawn;

	AStaticMeshActor* Katana = World->SpawnActor<AStaticMeshActor>(
		FVector::ZeroVector, FRotator::ZeroRotator, SpawnParams);
	if (!Katana)
	{
		return;
	}

	// 运行时要挂到骨骼上，必须 Movable
	Katana->SetMobility(EComponentMobility::Movable);

	UStaticMeshComponent* Comp = Katana->GetStaticMeshComponent();
	if (!Comp)
	{
		Katana->Destroy();
		return;
	}
	Comp->SetMobility(EComponentMobility::Movable);
	Comp->SetStaticMesh(WeaponMesh);
	// ★ 必须彻底无碰撞：弹簧臂的碰撞探针会撞到挂在手边的刀，
	//   表现是"按 D 相机穿进角色身体"；重叠还会把角色持续往一侧推。
	Comp->SetCollisionProfileName(TEXT("NoCollision"));
	Comp->SetCollisionEnabled(ECollisionEnabled::NoCollision);
	Comp->SetGenerateOverlapEvents(false);
	Comp->SetCanEverAffectNavigation(false);
	Comp->SetSimulatePhysics(false);
	Comp->SetCastShadow(true);
	Katana->AttachToComponent(Mesh, FAttachmentTransformRules::SnapToTargetNotIncludingScale, T.KatanaSocketName);
	// 几何对齐（单轴版，已验证 bladeVsFwd = 0°）：
	//   刀身长轴 -> 角色 actor 正前方
	//   然后**枚举**绕刀身轴的自转角，挑「刃口最朝下」的那个 —— 不靠手填
	const FVector Ext = WeaponMesh->GetBounds().BoxExtent;
	const int32 AxisBlade = (Ext.X >= Ext.Y && Ext.X >= Ext.Z) ? 0 : ((Ext.Y >= Ext.Z) ? 1 : 2);
	const int32 AxisA = (AxisBlade + 1) % 3;
	const int32 AxisB = (AxisBlade + 2) % 3;
	const int32 AxisEdge = (Ext[AxisA] >= Ext[AxisB]) ? AxisA : AxisB;

	FVector BladeLocal = FVector::ZeroVector; BladeLocal[AxisBlade] = 1.0f;
	// ★ 刃口在 -AxisEdge 一侧：实测把 +AxisEdge 对齐到下方时，看到的刀刃是朝上的，
	//   说明包围盒次长轴的正方向指的是**刀背**。这里取反，让「刃口」朝下。
	FVector EdgeLocal = FVector::ZeroVector;  EdgeLocal[AxisEdge] = -1.0f;

	const AActor* OwnerActor = Mesh->GetOwner();
	const FVector DesiredWorld =
		(OwnerActor ? OwnerActor->GetActorForwardVector() : Mesh->GetForwardVector()).GetSafeNormal();
	const FQuat SocketQuat = Mesh->GetSocketQuaternion(T.KatanaSocketName);
	const FVector DesiredSocket = SocketQuat.Inverse().RotateVector(DesiredWorld).GetSafeNormal();

	const FQuat AlignQuat = FQuat::FindBetweenNormals(BladeLocal, DesiredSocket);

	// 枚举自转角，选刃口最朝下的
	float BestRoll = 0.0f;
	float BestEdgeAngle = 999.0f;
	for (int32 Step = 0; Step < 4; ++Step)
	{
		const float Roll = -90.0f + 90.0f * Step;
		const FQuat Q = AlignQuat * FQuat(BladeLocal, FMath::DegreesToRadians(Roll));
		const FVector EdgeWorld = (SocketQuat * Q).RotateVector(EdgeLocal).GetSafeNormal();
		const float Ang = FMath::RadiansToDegrees(FMath::Acos(FMath::Clamp(
			FVector::DotProduct(EdgeWorld, FVector(0.0f, 0.0f, -1.0f)), -1.0f, 1.0f)));
		UE_LOG(LogUE_ArtEffect_StarSky, Log,
			TEXT("[AuroraSky] KatanaRoll: roll=%.0f edgeVsDown=%.1f deg"), Roll, Ang);
		if (Ang < BestEdgeAngle)
		{
			BestEdgeAngle = Ang;
			BestRoll = Roll;
		}
	}
	UE_LOG(LogUE_ArtEffect_StarSky, Log,
		TEXT("[AuroraSky] KatanaRoll: 选中 roll=%.0f (edgeVsDown=%.1f deg)"), BestRoll, BestEdgeAngle);

	const FQuat FinalQuat = AlignQuat
		* FQuat(BladeLocal, FMath::DegreesToRadians(BestRoll))
		* T.KatanaRotationOffset.Quaternion();

	Katana->SetActorRelativeRotation(FinalQuat.Rotator(), false, nullptr, ETeleportType::TeleportPhysics);
	Katana->SetActorRelativeLocation(T.KatanaOffset, false, nullptr, ETeleportType::TeleportPhysics);
	Katana->SetActorRelativeScale3D(FVector(T.KatanaScale));
	KatanaActor = Katana;

	UE_LOG(LogUE_ArtEffect_StarSky, Log,
		TEXT("[AuroraSky] Katana: '%s' 已挂到插槽 '%s'（offset=%s rot=%s scale=%.2f）。"),
		*WeaponMesh->GetName(), *T.KatanaSocketName.ToString(),
		*T.KatanaOffset.ToCompactString(), *T.KatanaRotationOffset.ToCompactString(), T.KatanaScale);
}

void UAuroraSkySubsystem::PlayAttackAndScheduleSky(const FAuroraSkySettings& Settings)
{
	const FAuroraSkyTransitionSettings& T = Settings.Transition;

	if (SkyPhase == EStarSkyPhase::Transitioning || SkyPhase == EStarSkyPhase::Star)
	{
		return;
	}

	USkeletalMeshComponent* Mesh = ResolvePlayerMesh();
	UAnimSequence* Attack = T.AttackAnimation.LoadSynchronous();
	if (!Attack)
	{
		UE_LOG(LogUE_ArtEffect_StarSky, Warning, TEXT("[AuroraSky] Attack: 招式动画加载失败，直接变天。"));
		StartSkyTransition();
		return;
	}

	// 「倒数第 N 帧」换算成秒：帧率 = (采样帧数 - 1) / 时长
	const float Length = Attack->GetPlayLength();
	const int32 NumKeys = Attack->GetNumberOfSampledKeys();
	const float FrameRate = (NumKeys > 1 && Length > KINDA_SMALL_NUMBER)
		? static_cast<float>(NumKeys - 1) / Length
		: 30.0f;
	// 统一折算成「绝对帧号」再换算成秒：
	//   bCountFramesFromStart = true  -> 直接用时间轴帧号 SkyStartFrame
	//   false                        -> 用倒数帧数 SkyStartFramesFromEnd
	const int32 TotalFrames = FMath::Max(1, NumKeys - 1);
	const int32 StartFrame = T.bCountFramesFromStart
		? FMath::Clamp(T.SkyStartFrame, 0, TotalFrames)
		: FMath::Clamp(TotalFrames - FMath::Max(0, T.SkyStartFramesFromEnd), 0, TotalFrames);
	AttackSkyTriggerTime = FMath::Clamp(static_cast<float>(StartFrame) / FrameRate, 0.0f, Length);
	AttackElapsed = 0.0f;
	bAttackPlaying = true;
	bAttackSkyFired = false;

	bool bPlayedByMontage = false;
	if (Mesh)
	{
		if (UAnimInstance* AnimInst = Mesh->GetAnimInstance())
		{
			// 优先动态蒙太奇：走 ABP 的槽位，位移/落地等状态机不受影响
			// ★ 招式动画（UE4 Mannequin 重定向过来）带 root motion，会把角色甩出去、卡在墙边。
			//   播放期间临时让 AnimInstance 忽略 root motion，播完在 UpdateAttackTimeline 里还原。
			SavedRootMotionMode = static_cast<uint8>(AnimInst->RootMotionMode);
			AnimInst->SetRootMotionMode(ERootMotionMode::IgnoreRootMotion);
			bRootMotionSuppressed = true;
			UAnimMontage* Montage = AnimInst->PlaySlotAnimationAsDynamicMontage(
				Attack, T.AttackSlotName, 0.05f, 0.1f, 1.0f, 1, 0.0f, 0.0f);
			bPlayedByMontage = (Montage != nullptr);
			ActiveAttackMontage = Montage;
			if (!bPlayedByMontage)
			{
				// 槽位不存在：退回单节点播放（会临时盖掉 ABP，播完自动恢复）
				// NEVER fall back to AnimationSingleNode: if the restore never runs the ABP stays
				// overridden and the character cannot walk. Skipping playback is the safe choice.
				UE_LOG(LogUE_ArtEffect_StarSky, Warning,
					TEXT("[AuroraSky] Attack: no slot in ABP, skipping playback to protect the AnimBlueprint."));
			}
		}
		else
		{
			UE_LOG(LogUE_ArtEffect_StarSky, Warning,
				TEXT("[AuroraSky] Attack: no AnimInstance, skipping playback to protect the AnimBlueprint."));
		}
	}
	else
	{
		UE_LOG(LogUE_ArtEffect_StarSky, Warning, TEXT("[AuroraSky] Attack: 找不到玩家骨骼网格，只变天不播动作。"));
	}

	UE_LOG(LogUE_ArtEffect_StarSky, Log,
		TEXT("[AuroraSky] Attack: '%s' play (%s), length %.3f s, %.1f fps, startFrame=%d of %d, trigger at %.4f s"),
		*Attack->GetName(),
		bPlayedByMontage ? TEXT("montage") : TEXT("singleNode"),
		Length, FrameRate, StartFrame, TotalFrames, AttackSkyTriggerTime);
}

void UAuroraSkySubsystem::UpdateAttackTimeline(float DeltaSeconds, const FAuroraSkySettings& Settings)
{
	if (!bAttackPlaying)
	{
		return;
	}

	AttackElapsed += DeltaSeconds;

	// ★ 用蒙太奇自身的播放位置作为时钟（和编辑器时间轴同一个时钟），
	//   自己累加 DeltaSeconds 会因为掉帧/暂停/播放速率而与动画实际进度脱节。
	float MontagePos = -1.0f;
	if (UAnimMontage* Montage = ActiveAttackMontage.Get())
	{
		if (USkeletalMeshComponent* M = PlayerMesh.Get())
		{
			if (UAnimInstance* AI = M->GetAnimInstance())
			{
				MontagePos = AI->Montage_GetPosition(Montage);
			}
		}
	}
	const float Clock = (MontagePos >= 0.0f) ? MontagePos : AttackElapsed;

	// 到点：天空开始变
	if (!bAttackSkyFired && Clock >= AttackSkyTriggerTime)
	{
		bAttackSkyFired = true;
		UE_LOG(LogUE_ArtEffect_StarSky, Log,
			TEXT("[AuroraSky] Attack: sky starts. montagePos=%.4f s elapsed=%.4f s trigger=%.4f s length=%.4f s framesFromEnd=%d"),
			MontagePos, AttackElapsed, AttackSkyTriggerTime,
			Settings.Transition.AttackAnimation.Get() ? Settings.Transition.AttackAnimation.Get()->GetPlayLength() : -1.0f,
			Settings.Transition.SkyStartFramesFromEnd);
		StartSkyTransition();
	}

	// 动作播完：把单节点模式还给 AnimBlueprint
	const UAnimSequence* Attack = Settings.Transition.AttackAnimation.Get();
	if (Attack && AttackElapsed >= Attack->GetPlayLength() + 0.05f)
	{
		if (bRootMotionSuppressed)
		{
			if (USkeletalMeshComponent* M = PlayerMesh.Get())
			{
				if (UAnimInstance* AI = M->GetAnimInstance())
				{
					AI->SetRootMotionMode(static_cast<ERootMotionMode::Type>(SavedRootMotionMode));
				}
			}
			bRootMotionSuppressed = false;
		}

		// ★ 显式停掉蒙太奇：只靠 LoopCount=1 自然结束不够，残留会让角色卡在招式姿势里滑行
		//   （速度正常、骨骼也在动，但看起来就是"走不了路"）。
		if (USkeletalMeshComponent* M = PlayerMesh.Get())
		{
			if (UAnimInstance* AI = M->GetAnimInstance())
			{
				if (UAnimMontage* Montage = ActiveAttackMontage.Get())
				{
					AI->Montage_Stop(0.15f, Montage);
					UE_LOG(LogUE_ArtEffect_StarSky, Log, TEXT("[AuroraSky] Attack: montage stopped explicitly."));
				}
			}
		if (false)
			UE_LOG(LogUE_ArtEffect_StarSky, Log, TEXT("[AuroraSky] Attack: root motion 已还原。"));
		}
		bAttackPlaying = false;

		if (USkeletalMeshComponent* Mesh = PlayerMesh.Get())
		{
			if (Mesh->GetAnimationMode() == EAnimationMode::AnimationSingleNode)
			{
				Mesh->SetAnimationMode(EAnimationMode::AnimationBlueprint);
			}
		}
	}
}

void UAuroraSkySubsystem::SetProgressFrozen(bool bFrozen)
{
	bProgressFrozen = bFrozen;
	UE_LOG(LogUE_ArtEffect_StarSky, Log, TEXT("[AuroraSky] ProgressFrozen = %s"), bFrozen ? TEXT("true") : TEXT("false"));
}

void UAuroraSkySubsystem::SetAxisTiltOverride(float Deg)
{
	AxisTiltOverrideDeg = Deg;
	UE_LOG(LogUE_ArtEffect_StarSky, Log,
		TEXT("[AuroraSky] AxisTilt override = %.1f deg (%s)"), Deg,
		Deg > 0.0f ? TEXT("正") : TEXT("负"));
}

void UAuroraSkySubsystem::UnequipKatana()
{
	if (AActor* Katana = KatanaActor.Get())
	{
		Katana->Destroy();
	}
	KatanaActor = nullptr;
	bKatanaAttempted = false;
	UE_LOG(LogUE_ArtEffect_StarSky, Log, TEXT("[AuroraSky] Katana: unequipped."));
}

void UAuroraSkySubsystem::SetKatanaAdjust(const FVector& InOffset, const FRotator& InRotation)
{
	AActor* Katana = KatanaActor.Get();
	if (!Katana)
	{
		UE_LOG(LogUE_ArtEffect_StarSky, Warning, TEXT("[AuroraSky] Katana: 还没装备刀。"));
		return;
	}

	Katana->SetActorRelativeRotation(InRotation, false, nullptr, ETeleportType::TeleportPhysics);
	Katana->SetActorRelativeLocation(InOffset, false, nullptr, ETeleportType::TeleportPhysics);

	UE_LOG(LogUE_ArtEffect_StarSky, Log,
		TEXT("[AuroraSky] Katana: 已设为 offset=%s rot=%s —— 满意就把这组值填进 Details 面板的 KatanaOffset / KatanaRotationOffset。"),
		*InOffset.ToCompactString(), *InRotation.ToCompactString());
}

FString UAuroraSkySubsystem::DescribeLights() const
{
	FString Result;

	if (const ASkyLight* SkyLight = SkyLightActor.Get())
	{
		if (const USkyLightComponent* Component = SkyLight->GetLightComponent())
		{
			const FColor C = Component->LightColor;
			Result += FString::Printf(TEXT(" | skyLight %.2f rgb(%d,%d,%d)"), Component->Intensity, C.R, C.G, C.B);
		}
	}

	if (const ADirectionalLight* Sun = SunActor.Get())
	{
		if (const UDirectionalLightComponent* Component = Cast<UDirectionalLightComponent>(Sun->GetLightComponent()))
		{
			const FColor C = Component->LightColor;
			Result += FString::Printf(TEXT(" | sun %.3f rgb(%d,%d,%d)"), Component->Intensity, C.R, C.G, C.B);
		}
	}

	if (StarSnapshot.bValid)
	{
		const FColor Star = StarSnapshot.SkyLightColor.ToFColor(true);
		Result += FString::Printf(TEXT(" | star-side rgb(%d,%d,%d)"), Star.R, Star.G, Star.B);
	}

	return Result;
}

float UAuroraSkySubsystem::ComputeSkyEnergy(float InRaw) const
{
	const FAuroraSkySettings Settings = GetActiveSettings();
	const float K = FMath::Clamp(Settings.Transition.SweepLogK, 0.01f, 200.0f);
	const float R = FMath::Clamp(InRaw, 0.0f, 1.0f);

	// 单条**对数曲线**：u = ln(1 + k·t) / ln(1 + k)
	//   t→0 时斜率最大（起手最快），之后一路放缓，全程平滑、没有拐点。
	//   k 只影响弯曲程度，端点仍然满足 u(0)=0、u(1)=1，所以总时长不受影响。
	return FMath::Loge(1.0f + K * R) / FMath::Loge(1.0f + K);
}

float UAuroraSkySubsystem::ComputeSweepAngleDegrees(float InReveal) const
{
	// 角度与能量**线性**对应：0→0°、1→180°。
	//
	// 原先是两段映射（前 SweepFocusRatio 走 0…FocusAngle，最后一小段补完 180°），
	// 那个"最后一小段"就是观感上「先快、再慢、最后突然快」的来源。现在全程一条曲线。
	const float R = FMath::Clamp(InReveal, 0.0f, 1.0f);
	return R * 180.0f;
}

void UAuroraSkySubsystem::UpdateDomeVisibility()
{
	if (!CachedDome)
	{
		return;
	}

	// 只有「捕获完成，并且着色器已经用这张 cube 烘过至少一帧」之后才显形。
	//
	//   默认阶段：CaptureStep == 0 但 bDefaultSkyCaptured == false → 藏起来，让原生天空真渲染
	//   捕获中：  CaptureStep != 0                              → 藏起来，别把星空拍进默认天空
	//   显形时机：CaptureStep 归零的那一帧，此时星空 cube 里已经是捕获到的默认天空了
	//
	// 少等这 6 帧的话，显形瞬间看到的是上一帧烘出来的**纯星空**，会闪一下。
	const bool bHide = bInitializedForPlay && (CaptureStep != 0 || !bDefaultSkyCaptured);
	CachedDome->SetActorHiddenInGame(bHide);
}

void UAuroraSkySubsystem::SpawnNativeSky(const FAuroraSkySettings& Settings)
{
	UWorld* World = GetWorld();
	if (!World)
	{
		return;
	}

	// 关卡里原本有就不动它（尊重作者摆的那一套）；只补齐缺的。
	bool bHasAtmosphere = false;
	bool bHasCloud = false;
	for (TActorIterator<ASkyAtmosphere> It(World); It; ++It)
	{
		bHasAtmosphere = true;
		break;
	}
	for (TActorIterator<AVolumetricCloud> It(World); It; ++It)
	{
		bHasCloud = true;
		break;
	}

	FActorSpawnParameters SpawnParams;
	SpawnParams.SpawnCollisionHandlingOverride = ESpawnActorCollisionHandlingMethod::AlwaysSpawn;

	if (!bHasAtmosphere)
	{
		TempAtmosphere = World->SpawnActor<ASkyAtmosphere>(FVector::ZeroVector, FRotator::ZeroRotator, SpawnParams);
	}

	if (!bHasCloud)
	{
		// 默认材质是 /Engine/EngineSky/VolumetricClouds/m_SimpleVolumetricCloud_Inst，
		// 不用配任何东西就能出一层原生体积云。
		TempCloud = World->SpawnActor<AVolumetricCloud>(FVector::ZeroVector, FRotator::ZeroRotator, SpawnParams);
	}

	UE_LOG(LogUE_ArtEffect_StarSky, Log,
		TEXT("[AuroraSky] Native sky for the default phase: atmosphere=%s, volumetric cloud=%s (spawned=%d/%d)."),
		bHasAtmosphere ? TEXT("level") : TEXT("spawned"),
		bHasCloud ? TEXT("level") : TEXT("spawned"),
		TempAtmosphere ? 1 : 0,
		TempCloud ? 1 : 0);
}

void UAuroraSkySubsystem::DestroyNativeSky()
{
	if (TempCaptureCube)
	{
		TempCaptureCube->Destroy();
		TempCaptureCube = nullptr;
	}
	if (TempCloud)
	{
		TempCloud->Destroy();
		TempCloud = nullptr;
	}
	if (TempAtmosphere)
	{
		TempAtmosphere->Destroy();
		TempAtmosphere = nullptr;
	}
}

void UAuroraSkySubsystem::BeginDefaultSkyCapture(const FAuroraSkySettings& Settings)
{
	UWorld* World = GetWorld();
	if (!World || !DefaultSkyRT || CaptureStep != 0)
	{
		return;
	}

	// 原生天空从进 Play 起就一直在渲染，LUT 和云的中间缓冲都是热的，
	// 所以这里只要拍一张，预热帧数不用多。
	FActorSpawnParameters SpawnParams;
	SpawnParams.SpawnCollisionHandlingOverride = ESpawnActorCollisionHandlingMethod::AlwaysSpawn;

	TempCaptureCube = World->SpawnActor<ASceneCaptureCube>(FVector::ZeroVector, FRotator::ZeroRotator, SpawnParams);
	if (TempCaptureCube)
	{
		if (USceneCaptureComponentCube* CaptureComponent = TempCaptureCube->FindComponentByClass<USceneCaptureComponentCube>())
		{
			CaptureComponent->TextureTarget = DefaultSkyRT;
			CaptureComponent->bCaptureEveryFrame = false;
			CaptureComponent->bCaptureOnMovement = false;
			// 只要天空：不在 show-only 列表里的几何一律不画
			CaptureComponent->PrimitiveRenderMode = ESceneCapturePrimitiveRenderMode::PRM_UseShowOnlyList;
			CaptureComponent->ShowOnlyActors.Empty();
			// 要的是线性 HDR 天空辐亮度，不走色调映射，也不套后处理
			CaptureComponent->CaptureSource = ESceneCaptureSource::SCS_SceneColorHDR;
			CaptureComponent->PostProcessBlendWeight = 0.0f;
			CaptureComponent->ShowFlags.SetToneCurve(false);
			CaptureComponent->ShowFlags.SetEyeAdaptation(false);
			CaptureComponent->ShowFlags.SetBloom(false);
			// 体积云必须画进来 —— 默认阶段看到的云就是从这里进 cube 的。
			// 注意体积云没有 show flag 开关（ShowFlags 里只有 Atmosphere），
			// 它由场景里是否存在 UVolumetricCloudComponent 决定，所以上面必须把 actor 摆着。
			CaptureComponent->ShowFlags.SetAtmosphere(true);

			// ★ 体积云是「半分辨率 + 时间重投影累积」出来的。只 CaptureScene() 一帧的话
			//   每个面都没有历史帧，云会被重投影拖成竖条纹。所以这里开连续捕获，
			//   让 6 个面各自累积二十来帧再读结果。
			//   bAlwaysPersistRenderingState：让临时的渲染状态（含时间历史）跨帧保留。
			CaptureComponent->bAlwaysPersistRenderingState = true;
			CaptureComponent->bCaptureEveryFrame = true;
		}
	}

	CaptureStep = 1;
	CaptureFrameCountdown = 2;
	UE_LOG(LogUE_ArtEffect_StarSky, Log,
		TEXT("[AuroraSky] Capturing native UE sky (atmosphere + volumetric clouds) into a %d^2 cube, %d frames of temporal accumulation ..."),
		DefaultSkyCubeResolution, GNativeSkyAccumFrames);
}

void UAuroraSkySubsystem::StepDefaultSkyCapture()
{
	if (CaptureStep == 0)
	{
		return;
	}
	if (--CaptureFrameCountdown > 0)
	{
		return;
	}

	if (CaptureStep == 1)
	{
		// 连续捕获已经开着，这里只是让它在第 1 帧就开始跑，然后等累积
		if (TempCaptureCube)
		{
			if (USceneCaptureComponentCube* CaptureComponent = TempCaptureCube->FindComponentByClass<USceneCaptureComponentCube>())
			{
				CaptureComponent->CaptureScene();
			}
		}
		CaptureStep = 2;
		CaptureFrameCountdown = GNativeSkyAccumFrames;
		return;
	}

	if (CaptureStep == 2)
	{
		// 累积够了：停掉连续捕获，让着色器开始采这张 cube（DefaultSkyReady=1），
		// 再等几帧让一次烘焙真正落地，之后才敢把穹顶显示出来。
		if (TempCaptureCube)
		{
			if (USceneCaptureComponentCube* CaptureComponent = TempCaptureCube->FindComponentByClass<USceneCaptureComponentCube>())
			{
				CaptureComponent->bCaptureEveryFrame = false;
			}
		}
		bDefaultSkyCaptured = true;
		CaptureStep = 3;
		CaptureFrameCountdown = 6;
		return;
	}

	// 收尾：拆掉临时相机 + 原生天空。穹顶在 UpdateDomeVisibility 里同一帧被放出来，
	// 它显示的就是刚捕获的那张天空，所以视觉上无缝。
	DestroyNativeSky();
	CaptureStep = 0;

	UE_LOG(LogUE_ArtEffect_StarSky, Log, TEXT("[AuroraSky] Native sky captured, dome takes over."));
}

void UAuroraSkySubsystem::ResolveLightActors(const FAuroraSkySettings& Settings)
{
	UWorld* World = GetWorld();
	if (!World)
	{
		return;
	}

	for (TActorIterator<ASkyLight> It(World); It; ++It)
	{
		SkyLightActor = *It;
		break;
	}
	for (TActorIterator<ADirectionalLight> It(World); It; ++It)
	{
		SunActor = *It;
		break;
	}
	for (TActorIterator<AExponentialHeightFog> It(World); It; ++It)
	{
		FogActor = *It;
		break;
	}

	// 快照「星空侧」现值：过渡终点必须等于关卡原本的样子
	if (ASkyLight* SkyLight = SkyLightActor.Get())
	{
		if (USkyLightComponent* Component = SkyLight->GetLightComponent())
		{
			StarSnapshot.SkyLightIntensity = Component->Intensity;
			// ULightComponentBase::LightColor 是 FColor（sRGB 语义），转成线性再存
			StarSnapshot.SkyLightColor = FLinearColor(Component->LightColor);
			StarSnapshot.LowerHemisphere = Component->LowerHemisphereColor;
			StarSnapshot.bValid = true;
		}
	}
	if (ADirectionalLight* Sun = SunActor.Get())
	{
		if (UDirectionalLightComponent* Component = Cast<UDirectionalLightComponent>(Sun->GetLightComponent()))
		{
			StarSnapshot.SunIntensity = Component->Intensity;
			StarSnapshot.SunColor = FLinearColor(Component->LightColor);
		}
	}
	if (AExponentialHeightFog* Fog = FogActor.Get())
	{
		if (UExponentialHeightFogComponent* Component = Fog->GetComponent())
		{
			StarSnapshot.FogDensity = Component->FogDensity;
			StarSnapshot.FogInscattering = Component->FogInscatteringLuminance;
		}
	}

	UE_LOG(LogUE_ArtEffect_StarSky, Log,
		TEXT("[AuroraSky] Light snapshot: sun %.2f / skylight %.2f / fog %.4f (valid=%d)"),
		StarSnapshot.SunIntensity, StarSnapshot.SkyLightIntensity, StarSnapshot.FogDensity,
		StarSnapshot.bValid ? 1 : 0);
}

void UAuroraSkySubsystem::ApplySkyBlend(float Alpha)
{
	if (!StarSnapshot.bValid)
	{
		return;
	}

	const FAuroraSkySettings Settings = GetActiveSettings();
	const FAuroraSkyTransitionSettings& T = Settings.Transition;
	const float A = FMath::Clamp(Alpha, 0.0f, 1.0f);

	if (ASkyLight* SkyLight = SkyLightActor.Get())
	{
		if (USkyLightComponent* Component = SkyLight->GetLightComponent())
		{
			Component->Intensity = FMath::Lerp(T.DefaultSkyLightIntensity, StarSnapshot.SkyLightIntensity, A);
			Component->LightColor = FMath::Lerp(T.DefaultSkyLightColor, StarSnapshot.SkyLightColor, A).ToFColor(true);
			Component->LowerHemisphereColor = FMath::Lerp(T.DefaultLowerHemisphereColor, StarSnapshot.LowerHemisphere, A);
			Component->MarkRenderStateDirty();
		}
	}
	if (ADirectionalLight* Sun = SunActor.Get())
	{
		if (UDirectionalLightComponent* Component = Cast<UDirectionalLightComponent>(Sun->GetLightComponent()))
		{
			Component->Intensity = FMath::Lerp(T.DefaultSunIntensity, StarSnapshot.SunIntensity, A);
			Component->LightColor = FMath::Lerp(T.DefaultSunColor, StarSnapshot.SunColor, A).ToFColor(true);
			Component->MarkRenderStateDirty();
		}
	}
	if (AExponentialHeightFog* Fog = FogActor.Get())
	{
		if (UExponentialHeightFogComponent* Component = Fog->GetComponent())
		{
			Component->FogDensity = FMath::Lerp(T.DefaultFogDensity, StarSnapshot.FogDensity, A);
			Component->FogInscatteringLuminance = FMath::Lerp(T.DefaultFogInscattering, StarSnapshot.FogInscattering, A);
			Component->MarkRenderStateDirty();
		}
	}
}

void UAuroraSkySubsystem::UpdateSkyTransition(float DeltaSeconds, const FAuroraSkySettings& Settings)
{
	if (SkyPhase != EStarSkyPhase::Transitioning)
	{
		return;
	}

	// 时间线要等「原生天空已经拍完、穹顶已经接手」才开始走。
	//
	// 按 R 之后有大约 15 帧（0.25 s）是在拍 cube + 等一次烘焙落地，这段时间屏幕上
	// 仍然是原生天空，什么都没变。如果现在就推进时间线，那 5 秒里会有 0.25 秒是浪费掉的，
	// 而且穹顶显形那一帧 reveal 已经不为 0 了，会闪一下。
	if (!bDefaultSkyCaptured || CaptureStep != 0)
	{
		return;
	}

	const float Duration = FMath::Max(Settings.Transition.Duration, 0.1f);
	// 冻结时不推进时间（配合 AuroraSky.SetReveal 观察固定进度下的形状）
	if (!bProgressFrozen)
	{
		TransitionElapsed += DeltaSeconds;
	}

	const float Raw = FMath::Clamp(TransitionElapsed / Duration, 0.0f, 1.0f);
	RawProgress = Raw;

	// 天空张开走「能量扩散」曲线：起步最快、之后一路减速（前快后慢）。
	// 绕 Axis3 的翻转角度是按张开角度算的，所以自动继承同一条曲线。
	StarReveal = ComputeSkyEnergy(Raw);
	RevealAngleDegrees = ComputeSweepAngleDegrees(StarReveal);

	// 灯光/雾**不跟**这条曲线：它走 SmoothStep 缓入缓出。
	// 否则地面会在起手那一瞬间跟着"啪"一下变黑，比天空还抢眼。
	ApplySkyBlend(FMath::SmoothStep(0.0f, 1.0f, Raw));

	if (Raw >= 1.0f)
	{
		SkyPhase = EStarSkyPhase::Star;
		RawProgress = 1.0f;
		StarReveal = 1.0f;
		RevealAngleDegrees = 180.0f;
		ApplySkyBlend(1.0f);
		UE_LOG(LogUE_ArtEffect_StarSky, Log,
			TEXT("[AuroraSky] Transition finished in %.2f s."), TransitionElapsed);
	}
}

void UAuroraSkySubsystem::DispatchBake(float InSkyTime)
{
	if (!SkyCubeRT || !DefaultSkyRT)
	{
		return;
	}

	// GetRenderTargetResource() 只能在渲染线程调用（内部有 assert），
	// 游戏线程要用 GameThread_GetRenderTargetResource()：只允许判空，不能解引用。
	FTextureRenderTargetResource* RTResource = SkyCubeRT->GameThread_GetRenderTargetResource();
	FTextureRenderTargetResource* DefaultRTResource = DefaultSkyRT->GameThread_GetRenderTargetResource();
	if (!RTResource || !DefaultRTResource)
	{
		if (!bLoggedNotReady)
		{
			bLoggedNotReady = true;
			UE_LOG(LogUE_ArtEffect_StarSky, Log, TEXT("[AuroraSky] Cube render target resource is not ready yet."));
		}
		return;
	}

	const int32 Size = SkyCubeRT->SizeX;

	const FAuroraSkySettings Settings = GetActiveSettings();
	FStarSkyRevealParams RevealParams;
	RevealParams.RevealAngle = FMath::DegreesToRadians(RevealAngleDegrees);
	RevealParams.RevealSoftAngle = FMath::DegreesToRadians(Settings.Transition.RevealSoftAngle);
	RevealParams.Center = RevealCenterDir;
	RevealParams.bDefaultSkyReady = bDefaultSkyCaptured;
	RevealParams.DefaultSkyScale = Settings.Transition.DefaultSkyScale;

	// 旋转轴绕 Axis3 的转角：随擦除角度线性长到设定值，
	// A = 90°（可见天空铺满）时正好到顶，之后的尾巴保持不再变。
	{
		const float SweepT = FMath::Clamp(RevealAngleDegrees / 90.0f, 0.0f, 1.0f);
		// AxisTilt 是按进度渐进施加的：SweepT=0 时没倾斜，结束时到达完整倾角。
	const float BaseTilt = (AxisTiltOverrideDeg > -1000.0f) ? AxisTiltOverrideDeg : Settings.Transition.AxisTilt;
	// ★ 不再乘 SweepT：倾角从缝出现的第一刻起就是完整的 BaseTilt，全程保持。
	//   （原来乘 SweepT 是「先竖直、边展开边旋到倾角」的两瓣转动效果。）
	RevealParams.AxisTilt = FMath::DegreesToRadians(BaseTilt);
	}

	// 资源解引用和 dispatch 都放在渲染线程做
	ENQUEUE_RENDER_COMMAND(AuroraSkyBake)(
		[RTResource, DefaultRTResource, Size, InSkyTime, RevealParams](FRHICommandListImmediate& RHICmdList)
		{
			FTextureRenderTargetCubeResource* CubeResource = RTResource->GetTextureRenderTargetCubeResource();
			FTextureRenderTargetCubeResource* DefaultResource = DefaultRTResource->GetTextureRenderTargetCubeResource();
			if (!CubeResource || !DefaultResource)
			{
				return;
			}

			FTextureRHIRef CubeTexture = CubeResource->TextureRHI;
			FUnorderedAccessViewRHIRef CubeUAV = CubeResource->GetUnorderedAccessViewRHI();
			FTextureRHIRef DefaultSkyTexture = DefaultResource->TextureRHI;
			if (!CubeTexture.IsValid() || !CubeUAV.IsValid() || !DefaultSkyTexture.IsValid())
			{
				return;
			}

			StarSky_DispatchAuroraSky(
				RHICmdList,
				CubeTexture.GetReference(),
				CubeUAV.GetReference(),
				DefaultSkyTexture.GetReference(),
				Size,
				InSkyTime,
				RevealParams);
		});
}
