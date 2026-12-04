// Copyright Epic Games, Inc. All Rights Reserved.

#pragma once

#include "CoreMinimal.h"
#include "AuroraSkySettings.generated.h"

class UMaterialInterface;
class UAnimSequence;
class UStaticMesh;

/**
 * 「UE 默认天空 → 星空」过渡的配置。
 *
 * 语义：
 *   · Default 侧（白天）由这里的字段手填；
 *   · Star 侧**不在这里** —— 它在过渡开始时从关卡里现值快照，
 *     保证过渡终点就是你原本看到的星空，不会被这个新功能改坏。
 */
USTRUCT(BlueprintType)
struct FAuroraSkyTransitionSettings
{
	GENERATED_BODY()

	/** 过渡时长（秒）。需求：5 秒 */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "过渡", meta = (ClampMin = "0.1"))
	float Duration = 5.0f;

	// ---- 擦除形状（绕「朝向那条线」旋转的两瓣） ----

	/**
	 * 擦除软边宽度（度）。
	 * 星空区域是「绕相机水平朝向旋转、半角为 RevealAngle 的楔形」，
	 * 边缘按这个宽度 smoothstep，避免出现硬阶跃。
	 */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "过渡|擦除", meta = (ClampMin = "0.0", ClampMax = "45.0"))
	float RevealSoftAngle = 3.0f;

	/**
	 * **主轴**相对「相机正前」的水平偏转（度）。
	 *
	 * 负值 = 朝左（逆时针，从角色背后看）；正值 = 朝右。
	 * 它绕竖直轴旋转 RevealCenter，因此 shader 里的
	 *   axis = center*cosβ + up*sinβ
	 *   ref  = up*cosβ - center*sinβ
	 *   Axis3 = cross(up, center)     ← 倾斜所绕的轴
	 * **全部一起跟着转**，不需要单独处理。
	 */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "过渡|擦除")
	float RevealYawDegrees = 0.0f;

	/**
	 * 屏幕可见天空对应的楔形半角（度）。
	 *
	 * 旋转轴是水平的，所以 A = 90° 时整个上半球（地平线以上）就已经全是星空 ——
	 * 屏幕上能看到的天空此时已经铺满，且收束点正好落在地平线上（被几何挡住，不穿帮）。
	 * 剩下的 90°→180° 只是补完地平线以下那半个球。
	 */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "过渡|擦除", meta = (ClampMin = "5.0", ClampMax = "179.0"))
	float SweepFocusAngle = 70.0f;

	/**
	 * 「可见天空那一段」占掉多少角度进度。
	 *
	 * 整球仍是 Duration 秒换完（0°→180°），这里只是把角度进度切成两段：
	 *   前 92% → 0°→SweepFocusAngle（把地平线以上的可见天空铺满）
	 *   后  8%  → SweepFocusAngle→180°（补完地平线以下那半个球）
	 * 之所以要切，是因为屏幕只看得到地平线以上、约 40% 的角度范围；
	 * 不切的话可见天空会在 1 秒多就铺满，剩下 3 秒多全在看不见的地方。
	 */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "过渡|擦除", meta = (ClampMin = "0.50", ClampMax = "0.995"))
	float SweepFocusRatio = 0.92f;

	/**
	 * 「前快后慢」的力度 —— 张开速率曲线 `u = 1 - (1-t)^p` 的指数 p。
	 *
	 * 模拟刀劈下去之后能量向两侧扩散：起手最快，然后不断减速。
	 *
	 *   p = 1   → 匀速（就是"太匀速"的那一版）
	 *   p = 2   → 起步速度是平均速度的 2 倍，半程走完 75%（默认）
	 *   p = 3   → 更狠，半程走完 87.5%
	 *
	 * 绕 Axis3 的翻转角度是按张开角度算的，所以它自动继承同一条曲线。
	 * 注意：灯光/雾的插值**不受这个影响**，仍然走 SmoothStep，避免地面跟着一起闪。
	 */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "过渡|擦除", meta = (ClampMin = "1.0", ClampMax = "6.0"))
	float SweepDecayPower = 2.0f;

	/**
	 * 对数速率曲线的强度系数 k（越大越"前快后慢"）。
	 *
	 * u = ln(1 + k·t) / ln(1 + k)
	 *   k = 1   → 近似线性
	 *   k = 9   → 前 1/3 走完约 62%，之后明显放缓（默认）
	 *   k = 30  → 起手极快，几乎瞬间到位
	 */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "过渡|擦除", meta = (ClampMin = "0.01"))
	float SweepLogK = 9.0f;

	/**
	 * 过渡结束时，旋转轴绕 **Axis3** 转过的角度（度）。
	 *
	 * Axis3 = `cross(Up, Fwd)` = 相机右方向，垂直于「竖直轴 Up 和朝向轴 Fwd 张成的竖直平面」。
	 * 让轴绕它转，等于让"刀口"在那个竖直平面里翻 —— 一边展开一边翻，
	 * 劈开的感觉更明显，而刀口在屏幕上仍然是竖线（因为 axis 和 ref 都没离开那个平面）。
	 *
	 *   0    = 不翻（顶点固定在地平线，左右完全对称）
	 *   负值  = 轴往地平线以下翻（顶点沉下去，楔形更"上宽下窄"，**推荐**）
	 *   正值  = 轴往天顶一侧翻（顶点升到地平线以上，顶部会先亮）
	 *
	 * 转角随擦除角度线性增长，A 到 90°（可见天空铺满）时达到这个值。
	 */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "过渡|擦除", meta = (ClampMin = "-80.0", ClampMax = "80.0"))
	float AxisTilt = -60.0f;

	// ---- 默认天空的捕获 ----

	/**
	 * 默认天空 cube 的边长（2 的幂；512 约 12 MB）。
	 *
	 * 默认阶段的天空不是这张图 —— 那是 UE **原生**天空（SkyAtmosphere + 体积云）在真渲染。
	 * 这张 cube 只在按 R 的那一刻拍一张，用来和星空做逐 texel 混合。
	 */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "过渡", meta = (ClampMin = "64", ClampMax = "1024"))
	int32 DefaultSkyResolution = 512;

	/**
	 * 默认天空的亮度倍率。
	 *
	 * 默认阶段显示的是 UE 原生天空（真渲染），捕获进 cube 的也是同一套东西，
	 * 所以这里正常情况下就是 **1.0** —— 改了会在穹顶接手的瞬间产生亮度跳变。
	 * 只有在需要刻意把白天侧压暗/提亮时才动它。
	 */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "过渡", meta = (ClampMin = "0.0"))
	float DefaultSkyScale = 1.0f;

	// ---- Default 侧（白天）参数 ----
	// 太阳取 1.0 lux：这张关卡的曝光是按夜景固定的，直接用引擎默认的 10 lux
	// 会把地面和墙打成纯白。SkyLight 用引擎默认的 1.0。

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "过渡|默认侧")
	float DefaultSunIntensity = 1.0f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "过渡|默认侧")
	FLinearColor DefaultSunColor = FLinearColor::White;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "过渡|默认侧")
	float DefaultSkyLightIntensity = 1.0f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "过渡|默认侧")
	FLinearColor DefaultSkyLightColor = FLinearColor::White;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "过渡|默认侧")
	FLinearColor DefaultLowerHemisphereColor = FLinearColor(0.35f, 0.37f, 0.40f, 1.0f);

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "过渡|默认侧")
	float DefaultFogDensity = 0.0f;

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "过渡|默认侧")
	FLinearColor DefaultFogInscattering = FLinearColor(0.34f, 0.44f, 0.62f, 1.0f);

	// ---- 按 R 时的「拔刀」动作 ----

	/** 按 R 要播的招式（GhostSamurai 的 UE4 Mannequin 动画，已设好重定向源） */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "过渡|动作")
	TSoftObjectPtr<UAnimSequence> AttackAnimation =
		TSoftObjectPtr<UAnimSequence>(FSoftObjectPath(
			TEXT("/Game/GhostSamurai_katana/Mannequin/Animation/Apose/Attack/Inplace/GhostSamurai_APose_Attack03_5_Inplace.GhostSamurai_APose_Attack03_5_Inplace")));

	/** 小白人手里那把刀（静态网格） */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "过渡|动作")
	TSoftObjectPtr<UStaticMesh> KatanaMesh =
		TSoftObjectPtr<UStaticMesh>(FSoftObjectPath(
			TEXT("/Game/GhostSamurai_katana/GhostSamurai_katana/Weapon/Mesh/SM_Katana01.SM_Katana01")));

	/**
	 * 刀挂在哪根插槽上。
	 *
	 * 默认用 Manny 自带的 **`HandGrip_R`** —— 它是作者给「手握道具」调好的基准
	 * （相对 hand_r：loc=(-7.01, 2.05, 0)、rot=yaw 90°），全网格**只有一份**。
	 *
	 * 之前用的自定义 `KatanaSocket` 有个坑：`AddSocket(bAddToSkeleton=true)` 会同时写进
	 * 网格和骨架，于是同名插槽存在两份；只改其中一份的话运行时可能拿到另一份（零旋转），
	 * 表现就是「刀朝向乱套」。所以这里改用唯一且带正确基准的 `HandGrip_R`。
	 */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "过渡|动作")
	FName KatanaSocketName = TEXT("HandGrip_R");

	/**
	 * 绕**刀身长轴**的自转角（度）。刀身方向由几何自动对齐到角色正前，
	 * 只剩这一个自由度需要人定：刀刃朝哪边。-90 = 刀刃朝下（已确认）。
	 */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "过渡|动作")
	float KatanaEdgeRoll = -90.0f;

	/** 刀相对插槽的额外偏移（装刀位置不对时用它微调） */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "过渡|动作")
	FVector KatanaOffset = FVector::ZeroVector;

	/**
	 * 刀相对插槽的额外旋转。
	 *
	 * **默认 yaw 180°**：`HandGrip_R` 的朝向是按「握持道具」调的，把刀直接放上去时
	 * 刀身会朝**反**（刀尖戳向身体/肩膀一侧）。绕 yaw 转 180° 之后刀身才顺着前臂往外伸。
	 *
	 * 注意 C++ 的 `FRotator(Pitch, Yaw, Roll)` 和 Python 的
	 * `unreal.Rotator(roll, pitch, yaw)` **参数顺序不同**，写反了会变成「绕刀身自己转」，
	 * 看起来只有刀刃翻面、方向没变。
	 */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "过渡|动作")
	FRotator KatanaRotationOffset = FRotator::ZeroRotator;

	/** 刀相对插槽的缩放 */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "过渡|动作", meta = (ClampMin = "0.01"))
	float KatanaScale = 1.0f;

	/**
	 * 动画**倒数第几帧**开始让天空变化。
	 * 按动画自己的帧率换算成时间（本例 332 帧 / 2.767 s = 120 fps，5 帧 = 0.042 s）。
	 */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "过渡|动作", meta = (ClampMin = "0"))
	int32 SkyStartFramesFromEnd = 227;

	/**
	 * 是否按「编辑器时间轴上的**正数帧号**」配置起变时刻（所见即所填）。
	 *
	 * 勾上时用 SkyStartFrame；关掉时退回 SkyStartFramesFromEnd（倒数帧数）。
	 * 两者都只是「第几帧」，最终都会按动画自己的帧率换算成秒。
	 */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "过渡|动作")
	bool bCountFramesFromStart = true;

	/** 起变帧号（时间轴坐标，0 = 第 0 帧）。本动画 332 帧 / 120 fps。 */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "过渡|动作", meta = (ClampMin = "0"))
	int32 SkyStartFrame = 75;

	/**
	 * 按 R 时是否播动作。
	 *
	 * **当前默认 false**：拿刀/出招这条链路把角色的骨骼资产改坏过一次（走路都不正常），
	 * 已经把 `SKM_Quinn_Simple` / `SK_Mannequin` 从引擎模板还原回原样，
	 * 这个开关先关掉，等确认基础 locomotion 正常后再一项一项重新打开。
	 * 关掉时按 R 退回「直接变天」的老行为，且完全不会 spawn 刀、不会碰 AnimBlueprint。
	 */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "过渡|动作")
	bool bPlayAttackOnR = true;

	/** 播放槽位名（动态蒙太奇用；没有这个槽会自动退回单节点播放） */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "过渡|动作")
	FName AttackSlotName = TEXT("DefaultSlot");
};

/**
 * 星空的运行时配置。
 *
 * 注意：**星云/极光/星星的画面参数已经全部固化在 AuroraSky.usf 的编译期常量里**
 * （见方案文档 v2 §3.1 / §3.2 的「材质实际」列），这里不再暴露它们 ——
 * 那样做可以把 uniform 数量降到最低，循环上界变成字面量，显著降低每个 texel 的开销。
 *
 * 想改观感就去改 `Project/Shaders/Private/AuroraSky.usf` 顶部的 #define 与 static const，
 * 改完重启编辑器即可（只需重编着色器，不用重编 C++）。
 *
 * 这里保留的都是**运行时确实需要**的项，重点是画质 / 平滑度的权衡。
 */
USTRUCT(BlueprintType)
struct FAuroraSkySettings
{
	GENERATED_BODY()

	/** 天空材质（必须 Unlit + Opaque + bIsSky，采样名为 AuroraSkyCube 的 Cube 贴图） */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "渲染")
	TObjectPtr<UMaterialInterface> SkyMaterial = nullptr;

	/**
	 * 烘焙用 Cube 单面分辨率。
	 * 1024² 时点状恒星是锐利的圆点；512 已经够用；256 会糊成方块。
	 * 显存占用 = 面数 × 分辨率² × 8 字节（RGBA16F）：1024 → 约 50 MB。
	 */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "渲染", meta = (ClampMin = "32", ClampMax = "2048"))
	int32 CubeResolution = 1024;

	/**
	 * 烘焙频率（Hz）。
	 * 每次烘焙 = 一次 dispatch 算完全部 6 个面。
	 * 注意成本随分辨率呈平方增长：1024² × 6 × 15 Hz 已经不轻，
	 * 想降开销优先调这里或降分辨率。
	 */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "渲染", meta = (ClampMin = "1", ClampMax = "240"))
	float UpdateFrequency = 15.0f;

	/** 最终天空亮度倍率（材质参数 SkyIntensity），用来和 UE 的曝光/色调映射对齐。 */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "渲染", meta = (ClampMin = "0.0"))
	float SkyIntensity = 1.0f;

	/** 出生时是否在没有穹顶的世界里自动补一个 */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "渲染")
	bool bAutoSpawnDome = true;

	/** 天空演化时间倍率（0 = 暂停） */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "全局")
	float SkyTimeScale = 1.0f;

	/** 起始时间偏移（秒），用于和 Unity 对齐某一帧 */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "全局")
	float SkyTimeOffset = 0.0f;

	/** 「默认天空 → 星空」过渡配置（按 R 触发） */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "过渡")
	FAuroraSkyTransitionSettings Transition;
};
