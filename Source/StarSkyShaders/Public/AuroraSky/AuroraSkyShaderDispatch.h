// Copyright Epic Games, Inc. All Rights Reserved.

#pragma once

#include "CoreMinimal.h"

class FRHICommandList;
class FRHITexture;
class FRHIUnorderedAccessView;
class FRHIShaderResourceView;

/**
 * 「默认天空 → 星空」的擦除参数。全部由 UAuroraSkySubsystem 每帧算好传进来，
 * 着色器里只做纯算术（方位角 → 掩码 → 混合），方便逐步验证。
 */
struct STARSKYSHADERS_API FStarSkyRevealParams
{
	/** 星空区域半角（弧度）：0 = 全默认天空，PI = 全星空 */
	float RevealAngle = 0.0f;

	/** 软边宽度（弧度） */
	float RevealSoftAngle = 0.07f;

	/**
	 * 两瓣的**旋转轴** = 相机水平朝向（UE 世界坐标，Z 分量会被忽略）。
	 * 轴是水平的 ⟹ 楔形的收束点落在地平线上（正前 / 正后）⟹ 天然「上大下小」。
	 */
	FVector Center = FVector(1.0, 0.0, 0.0);

	/** 默认天空 cube 是否已经捕获好；0 时着色器直接输出纯星空（= 老行为） */
	bool bDefaultSkyReady = false;

	/** 默认天空的亮度倍率，用来对齐曝光 */
	float DefaultSkyScale = 1.0f;

	/**
	 * 旋转轴绕 **Axis3**（= cross(Up, Center)，即相机右方向）转过的角度（弧度）。
	 *
	 * Axis3 垂直于「旧轴 Up 和当前轴 Fwd 张成的竖直平面」，所以绕它转时
	 * 刀口在屏幕上仍是竖线，变的只是楔形的上下对称性：
	 *   负值 → 顶点沉到地平线以下（楔形更"上大下小"，过渡更稳）
	 *   正值 → 顶点升到地平线以上（顶部会先亮）
	 */
	float AxisTilt = 0.0f;
};

/**
 * 在渲染线程把星空烘到 cube 贴图的全部 6 个面上（一次 dispatch）。
 *
 * 天空参数全部固化在 AuroraSky.usf 里。
 *
 * 函数由 StarSkyShaders 模块导出，调用方完全不需要接触 FGlobalShader 类型，
 * 因此避开跨模块导出 shader 类型的链接问题。
 *
 * @param CubeTexture   cube RT 的 RHI 贴图（会被在 SRV / UAV 间切屏障）
 * @param CubeUAV       覆盖全部 6 个 slice 的 UAV
 * @param DefaultSky    运行时捕获的「UE 默认天空」cube 的 SRV（可以为空）
 * @param CubeSize      单面边长（texel）
 * @param SkyTime       天空演化时间（秒）
 * @param Params        擦除过渡参数
 */
STARSKYSHADERS_API void StarSky_DispatchAuroraSky(
	FRHICommandList& RHICmdList,
	FRHITexture* CubeTexture,
	FRHIUnorderedAccessView* CubeUAV,
	FRHITexture* DefaultSky,
	int32 CubeSize,
	float SkyTime,
	const FStarSkyRevealParams& Params);
