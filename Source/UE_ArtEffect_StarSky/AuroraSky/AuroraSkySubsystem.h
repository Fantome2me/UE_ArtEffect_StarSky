// Copyright Epic Games, Inc. All Rights Reserved.

#pragma once

#include "CoreMinimal.h"
#include "Subsystems/WorldSubsystem.h"
#include "AuroraSky/AuroraSkySettings.h"
#include "AuroraSkySubsystem.generated.h"

class UTextureRenderTargetCube;
class UMaterialInstanceDynamic;
class AAuroraSkyDome;
class ASkyLight;
class ADirectionalLight;
class AExponentialHeightFog;
class ASkyAtmosphere;
class AVolumetricCloud;
class ASceneCaptureCube;
class USkeletalMeshComponent;

/** 「默认天空 → 星空」的三段状态 */
UENUM()
enum class EStarSkyPhase : uint8
{
	Default,
	Transitioning,
	Star
};

/**
 * 动态星空总控（方案 2.1 节的数据流）。
 *
 *   SkyTime
 *        ↓
 *   FAuroraSkyCS  (cube；所有天空参数是编译期常量)
 *        ↓
 *   UTextureRenderTargetCube (PF_FloatRGBA, 带 UAV)
 *        ↓
 *   M_AuroraSky (Unlit + bIsSky) 采样 cube
 *        ↓
 *   穹顶球体 + SkyLight Real Time Capture
 *
 * 烘焙节奏：按 `UpdateFrequency` 节流，每次烘焙用**一次 dispatch 算完全部 6 个面**。
 * 成本是 `分辨率² × 6 × 频率`，所以在 1024 / 15 Hz 下开销不小 —— 要降就降这两项。
 *
 * 进 Play 后分三段：
 *   Default       穹顶隐藏，UE **原生**天空（SkyAtmosphere + 体积云）真渲染，云是会动的
 *   Transitioning 按 R：先把原生天空捕获成 cube → 穹顶接手 → 5 秒方位角擦除
 *   Star          全星空，灯光/雾参数严格等于关卡原值
 *
 * 在编辑器世界里也会 tick（IsTickableInEditor），不打 PIE 也能看到动态星空；
 * 编辑器世界没有 PlayerController，所以永远停在 Star 段（纯星空），和以前一样。
 */
UCLASS()
class UAuroraSkySubsystem : public UTickableWorldSubsystem
{
	GENERATED_BODY()

public:
	//~ Begin USubsystem
	virtual void Initialize(FSubsystemCollectionBase& Collection) override;
	virtual void Deinitialize() override;
	//~ End USubsystem

	//~ Begin FTickableGameObject
	virtual void Tick(float DeltaTime) override;
	virtual TStatId GetStatId() const override;
	virtual bool IsTickable() const override { return bSkyEnabled; }
	virtual bool IsTickableInEditor() const override { return true; }
	//~ End FTickableGameObject

	/** 打开 / 关闭整个星空系统（关闭后停止 tick，不再烘焙） */
	UFUNCTION(BlueprintCallable, Category = "AuroraSky")
	void SetSkyEnabled(bool bInEnabled);

	UFUNCTION(BlueprintCallable, Category = "AuroraSky")
	bool IsSkyEnabled() const { return bSkyEnabled; }

	/** 立刻烘焙一次（不等节流） */
	UFUNCTION(BlueprintCallable, Category = "AuroraSky")
	void BakeNow();

	UFUNCTION(BlueprintCallable, Category = "AuroraSky")
	AAuroraSkyDome* GetActiveDome() const { return CachedDome; }

	UFUNCTION(BlueprintCallable, Category = "AuroraSky")
	int32 GetCubeResolution() const { return CubeResolution; }

	UFUNCTION(BlueprintCallable, Category = "AuroraSky")
	UTextureRenderTargetCube* GetSkyCubeRenderTarget() const { return SkyCubeRT; }

	/** 天空已演化的时间（秒） */
	UFUNCTION(BlueprintCallable, Category = "AuroraSky")
	float GetSkyTime() const { return SkyTime; }

	/** 开始「默认天空 → 星空」的 5 秒过渡（按 R 或控制台 AuroraSky.StartTransition 触发） */
	UFUNCTION(BlueprintCallable, Category = "AuroraSky|过渡")
	void StartSkyTransition();

	UFUNCTION(BlueprintCallable, Category = "AuroraSky|过渡")
	EStarSkyPhase GetSkyPhase() const { return SkyPhase; }

	/** 当前擦除进度：0 = 全默认天空，1 = 全星空 */
	UFUNCTION(BlueprintCallable, Category = "AuroraSky|过渡")
	float GetStarReveal() const { return StarReveal; }

	/** 直接设擦除进度（调试用；会打断正在进行的过渡） */
	UFUNCTION(BlueprintCallable, Category = "AuroraSky|过渡")
	void SetStarReveal(float InReveal);

	/** 当前擦除楔形的半角（度）：0 = 全默认天空，180 = 全星空 */
	UFUNCTION(BlueprintCallable, Category = "AuroraSky|过渡")
	float GetRevealAngleDegrees() const { return RevealAngleDegrees; }

	/** 当前擦除中心的世界方向（水平单位向量，进 Play 按 R 时取相机水平朝向并固定下来） */
	UFUNCTION(BlueprintCallable, Category = "AuroraSky|过渡")
	FVector GetRevealCenterDirection() const { return RevealCenterDir; }

	/** 默认天空 cube 是否已经捕获好了 */
	UFUNCTION(BlueprintCallable, Category = "AuroraSky|过渡")
	bool IsDefaultSkyCaptured() const { return bDefaultSkyCaptured; }

	/** 调试用：请求下一帧走一次「按 R」的分支（不需要窗口焦点） */
	void RequestSimulatedR() { bPendingSimulatedR = true; }

	/** 调试用：把当前太阳 / SkyLight 的强度与颜色拼成一行字符串（`AuroraSky.Status` 用） */
	FString DescribeLights() const;

	/** 调试用：实时改刀的握持偏移/旋转（`AuroraSky.Katana` 用） */
	void SetKatanaAdjust(const FVector& InOffset, const FRotator& InRotation);

	/** 卸下刀（调试用，也可用于运行时关闭武器） */
	UFUNCTION(BlueprintCallable, Category = "AuroraSky")
	void UnequipKatana();

	/** 调试用：覆盖 AxisTilt（度），让缝的倾斜可以运行时翻转 */
	void SetAxisTiltOverride(float Deg);

	/** 调试用：冻结/解冻过渡进度，便于精确观察某个进度下的形状 */
	void SetProgressFrozen(bool bFrozen);

static UAuroraSkySubsystem* Get(const UWorld* World);

private:
	void ResolveDome();
	FAuroraSkySettings GetActiveSettings() const;
	void EnsureRenderTarget(int32 Resolution);
	void EnsureDefaultSkyRenderTarget(int32 Resolution);
	void ReleaseRenderTarget();
	void BindCubeToDome(const FAuroraSkySettings& Settings);
	void DispatchBake(float InSkyTime);

	// ---- 过渡 ----

	/** 每帧：推进过渡时间线，并插值 SkyLight / 太阳 / 雾 */
	void UpdateSkyTransition(float DeltaSeconds, const FAuroraSkySettings& Settings);

	/** 找到关卡的 SkyLight / 太阳 / 雾，并快照它们的「星空侧」现值 */
	void ResolveLightActors(const FAuroraSkySettings& Settings);

	/** 按 Alpha（0=默认白天，1=星空）把灯光/雾插到目标值 */
	void ApplySkyBlend(float Alpha);

	/** 擦除进度 -> 楔形半角（度）；让屏幕可见区域占掉大部分进度 */
	float ComputeSweepAngleDegrees(float InReveal) const;

	/**
	 * 线性时间进度 -> 「天空张开能量」u = 1 - (1-t)^p。
	 *
	 * 模拟刀劈之后能量向两侧扩散：起手冲量最大，之后不断减速（前快后慢）。
	 * 只作用于天空张开（以及跟它绑定的 Axis3 翻转），灯光/雾仍走 SmoothStep。
	 */
	float ComputeSkyEnergy(float InRaw) const;

	/** 捕获期间 / 默认阶段藏起穹顶；捕获完成后显示 */
	void UpdateDomeVisibility();

	// ---- 按 R 的「拔刀」流程 ----

	/** 把刀装到玩家骨骼的插槽上（只做一次；换 Pawn 会重做） */
	void EquipKatana(const FAuroraSkySettings& Settings);

	/** 按 R：播招式，并记下「倒数第 N 帧」对应的时刻 */
	void PlayAttackAndScheduleSky(const FAuroraSkySettings& Settings);

	/** 每帧：到点了就把天空过渡踢起来 */
	void UpdateAttackTimeline(float DeltaSeconds, const FAuroraSkySettings& Settings);

	/** 玩家 Pawn 的骨骼网格（找不到会重置缓存） */
	USkeletalMeshComponent* ResolvePlayerMesh();

	/**
	 * 运行时把 UE4 Mannequin 骨架登记为 Manny 骨架的「兼容骨架」。
	 *
	 * ★ 只在内存里改，**绝不调用 MarkPackageDirty / 存盘**。
	 *   上一版把这条写进骨架资产并存了盘，结果整个角色的 locomotion 都坏了，
	 *   而且 `Content/Characters/Mannequins/` 在 .gitignore 里、没有版本可回退。
	 */
	void EnsureAttackRetargetCompatible(const FAuroraSkySettings& Settings);

	/**
	 * 默认阶段：把 UE 原生天空补齐（关卡里没有 SkyAtmosphere / VolumetricCloud 时临时生成）。
	 *
	 * 关卡里的这两个 actor 在最初落地时被删掉了（和星空叠加会发白），
	 * 所以这里按需补回来，让「默认天空」是真正的原生天空 —— 带会动的体积云。
	 */
	void SpawnNativeSky(const FAuroraSkySettings& Settings);

	/** 拆掉 SpawnNativeSky 生成的东西 */
	void DestroyNativeSky();

	/** 运行时捕获一张「UE 默认天空」到 DefaultSkyRT（原生天空已经摆在场景里，这里只拍） */
	void BeginDefaultSkyCapture(const FAuroraSkySettings& Settings);
	void StepDefaultSkyCapture();

	UPROPERTY(Transient)
	TObjectPtr<UTextureRenderTargetCube> SkyCubeRT;

	UPROPERTY(Transient)
	TObjectPtr<AAuroraSkyDome> CachedDome;

	/** 运行时捕获的「UE 默认天空」cube */
	UPROPERTY(Transient)
	TObjectPtr<UTextureRenderTargetCube> DefaultSkyRT;

	UPROPERTY(Transient)
	TObjectPtr<ASkyAtmosphere> TempAtmosphere;

	UPROPERTY(Transient)
	TObjectPtr<AVolumetricCloud> TempCloud;

	UPROPERTY(Transient)
	TObjectPtr<ASceneCaptureCube> TempCaptureCube;

	TWeakObjectPtr<ASkyLight> SkyLightActor;
	TWeakObjectPtr<ADirectionalLight> SunActor;
	TWeakObjectPtr<AExponentialHeightFog> FogActor;

	/** 「星空侧」现值快照 */
	struct FStarLightSnapshot
	{
		bool bValid = false;
		float SunIntensity = 0.0f;
		FLinearColor SunColor = FLinearColor::White;
		float SkyLightIntensity = 1.0f;
		FLinearColor SkyLightColor = FLinearColor::White;
		FLinearColor LowerHemisphere = FLinearColor::White;
		float FogDensity = 0.0f;
		FLinearColor FogInscattering = FLinearColor::Black;
	};
	FStarLightSnapshot StarSnapshot;

	EStarSkyPhase SkyPhase = EStarSkyPhase::Star;

	/** 当前擦除进度 0..1 = 「天空张开能量」（已经过前快后慢曲线），实际楔形半角见 RevealAngleDegrees */
	float StarReveal = 1.0f;

	/** 线性时间进度 0..1（未经曲线），用于日志与调试对齐 */
	float RawProgress = 1.0f;

public:
	/** 线性时间进度（调试用） */
	UFUNCTION(BlueprintCallable, Category = "AuroraSky|过渡")
	float GetRawProgress() const { return RawProgress; }

private:

	/** 当前擦除楔形半角（度） */
	float RevealAngleDegrees = 180.0f;

	/** 擦除中心的水平方向（世界轴；按 R 时固定下来） */
	FVector RevealCenterDir = FVector::ForwardVector;

	/** 过渡已用时间 */
	float TransitionElapsed = 0.0f;

	/** 默认天空捕获的状态机 */
	int32 CaptureStep = 0;
	int32 CaptureFrameCountdown = 0;

	/** 默认天空 cube 是否已经捕获好（= 着色器里 DefaultSkyReady） */
	bool bDefaultSkyCaptured = false;

	/** 已经做过一次「进 Play 初始化」了吗 */
	bool bInitializedForPlay = false;

	/** 调试用：下一帧当作按了一次 R */
	bool bPendingSimulatedR = false;

	// ---- 拔刀动作 ----

	/** 玩家骨骼网格 / 手里的刀 */
	TWeakObjectPtr<USkeletalMeshComponent> PlayerMesh;
	TWeakObjectPtr<AActor> KatanaActor;

	/** 动作是否正在推进 */
	bool bAttackPlaying = false;

	/** 动作已播时间 */
	float AttackElapsed = 0.0f;

	/** 播到第几秒该踢起天空（= 动画时长 - 5 帧） */
	float AttackSkyTriggerTime = 0.0f;

	/** 这一刀的天空是否已经踢起来了 */
	bool bAttackSkyFired = false;
	bool bKatanaAttempted = false;
	float AxisTiltOverrideDeg = -9999.0f;
	bool bProgressFrozen = false;

	/** 播放招式期间临时屏蔽 root motion（还原用） */
	bool bRootMotionSuppressed = false;
	uint8 SavedRootMotionMode = 0;

	/** 正在播的招式蒙太奇（播完要显式停掉，否则角色会卡在招式姿势里滑行） */
	TWeakObjectPtr<UAnimMontage> ActiveAttackMontage;

	/** 已经绑到材质上的那张 RT，用来避免每帧重设贴图参数 */
	TWeakObjectPtr<UTexture> LastBoundTexture;

	/** 上次绑定时使用的 MID；MID 若被重建（例如改材质/改设置），贴图参数需要重新绑一次 */
	TWeakObjectPtr<UMaterialInstanceDynamic> LastBoundMID;

	/** RT 刚创建 / 刚重建：下一帧无条件烘一次，避免开头天空是黑的 */
	bool bNeedsBake = true;

	bool bSkyEnabled = true;
	bool bLoggedNotReady = false;

	float SkyTime = 0.0f;

	/** 距下次烘焙还剩多少秒 */
	float TimeUntilNextBake = 0.0f;

	int32 CubeResolution = 0;
	int32 DefaultSkyCubeResolution = 0;
};
