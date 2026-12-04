// Copyright Epic Games, Inc. All Rights Reserved.

#include "AuroraSky/AuroraSkyShaderDispatch.h"

#include "AuroraSky/AuroraSkyShaders.h"
#include "GlobalShader.h"
#include "RenderGraphUtils.h"
#include "RHI.h"
#include "RHICommandList.h"
#include "RHIResources.h"
#include "RHIStaticStates.h"

namespace
{
	/**
	 * 默认天空 cube 的 SRV 缓存。
	 *
	 * 只在渲染线程访问。SRV 自己持有 texture 的引用，所以即使 RT 被重建，
	 * 缓存里的指针也不会悬空（旧 texture 会活到 SRV 释放为止）。
	 */
	FRHITexture* GCachedDefaultSkyTexture = nullptr;
	FShaderResourceViewRHIRef GCachedDefaultSkySRV;

	FRHIShaderResourceView* GetDefaultSkySRV(FRHICommandList& RHICmdList, FRHITexture* DefaultSky)
	{
		if (GCachedDefaultSkyTexture != DefaultSky || !GCachedDefaultSkySRV.IsValid())
		{
			// 必须显式给维度（否则 RHI 直接 assert），而且要按 shader 参数声明的
			// TextureCube 来建 —— cube RT 底层是 6 个 slice 的数组，两种视图都合法，
			// 但只有 TextureCube 能绑到 TextureCube 参数上。
			GCachedDefaultSkySRV = RHICmdList.CreateShaderResourceView(
				DefaultSky, FRHIViewDesc::CreateTextureSRV().SetDimension(ETextureDimension::TextureCube));
			GCachedDefaultSkyTexture = DefaultSky;
		}

		return GCachedDefaultSkySRV.GetReference();
	}
}

void StarSky_DispatchAuroraSky(
	FRHICommandList& RHICmdList,
	FRHITexture* CubeTexture,
	FRHIUnorderedAccessView* CubeUAV,
	FRHITexture* DefaultSky,
	int32 CubeSize,
	float SkyTime,
	const FStarSkyRevealParams& Params)
{
	// DefaultSky 必须始终有效：D3D12 下给一个空 SRV 会让整张图变成垃圾。
	// UAuroraSkySubsystem 保证它总是存在（未捕获时是一张全黑的 cube）。
	if (!CubeTexture || !CubeUAV || !DefaultSky || CubeSize <= 0)
	{
		return;
	}

	FAuroraSkyCS::FParameters ShaderParams;
	ShaderParams.RWOutput = CubeUAV;
	ShaderParams.CubeSize = static_cast<uint32>(CubeSize);
	ShaderParams.SkyTime = SkyTime;

	ShaderParams.DefaultSkyCube = GetDefaultSkySRV(RHICmdList, DefaultSky);
	ShaderParams.DefaultSkySampler = TStaticSamplerState<SF_Bilinear, AM_Clamp, AM_Clamp, AM_Clamp>::GetRHI();
	ShaderParams.DefaultSkyReady = Params.bDefaultSkyReady ? 1.0f : 0.0f;
	ShaderParams.DefaultSkyScale = Params.DefaultSkyScale;
	ShaderParams.RevealAngle = FMath::Clamp(Params.RevealAngle, 0.0f, PI);
	ShaderParams.RevealSoftAngle = FMath::Max(Params.RevealSoftAngle, 1.0e-4f);
	ShaderParams.RevealAxisTilt = Params.AxisTilt;
	// UE 世界 (X 前 / Y 右 / Z 上) -> shader 的 Y-up：(X, Y, Z) -> (X, Z, -Y)
	// Center 是水平的旋转轴，所以映射后 y 分量为 0。
	ShaderParams.RevealCenter = FVector3f(
		static_cast<float>(Params.Center.X),
		0.0f,
		static_cast<float>(-Params.Center.Y));

	TShaderMapRef<FAuroraSkyCS> ComputeShader(GetGlobalShaderMap(GMaxRHIFeatureLevel));

	const int32 Groups = FMath::DivideAndRoundUp(CubeSize, 8);
	// z 方向 = 6 个面，一次 dispatch 全部写完
	const FIntVector GroupCount(Groups, Groups, 6);

	// 上一帧这张 cube 是当 SRV 被天空材质采样的，写之前必须先切到 UAV，写完再切回来
	RHICmdList.Transition(FRHITransitionInfo(CubeTexture, ERHIAccess::SRVMask, ERHIAccess::UAVCompute));

	// 默认天空 cube 是场景捕获写的，写完没人再切过它的状态，这里强制切到 SRV
	RHICmdList.Transition(FRHITransitionInfo(DefaultSky, ERHIAccess::Unknown, ERHIAccess::SRVMask));

	FComputeShaderUtils::Dispatch(RHICmdList, ComputeShader, ShaderParams, GroupCount);

	RHICmdList.Transition(FRHITransitionInfo(CubeTexture, ERHIAccess::UAVCompute, ERHIAccess::SRVMask));
}
