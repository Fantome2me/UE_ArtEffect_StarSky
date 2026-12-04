// Copyright Epic Games, Inc. All Rights Reserved.

#pragma once

#include "CoreMinimal.h"
#include "Kismet/BlueprintFunctionLibrary.h"
#include "AuroraSkyEditorUtils.generated.h"

class USkeletalMesh;
class USkeletalMeshSocket;
class USkeleton;
class UAnimSequence;

/**
 * 星空工程里做「拿刀 + 播招式」时缺的几块引擎接口。
 *
 * UE 5.8 的 Python 只暴露了 `SkeletalMeshEditorSubsystem.remove_socket / rename_socket`，
 * 没有 `add_socket`，也没暴露 `USkeleton::AddCompatibleSkeleton` /
 * `UAnimSequence::SetRetargetSourceAsset`。这三个又恰好是把 UE4 Mannequin 的动画
 * 用到 UE5 Manny 上必须的，所以在这里补一层 BlueprintCallable 让 Python 能调。
 */
UCLASS()
class UAuroraSkyEditorUtils : public UBlueprintFunctionLibrary
{
	GENERATED_BODY()

public:
	/**
	 * 在骨骼网格上添加（或更新）一个插槽，并同时写进骨架资产。
	 *
	 * @param Mesh            要加插槽的骨骼网格（例如角色的 SKM_Quinn_Simple）
	 * @param SocketName      插槽名，例如 KatanaSocket
	 * @param BoneName        挂在哪个骨骼上，例如 hand_r
	 * @param Location/Rotation/Scale  相对该骨骼的偏移
	 * @return 成功返回 true
	 */
	UFUNCTION(BlueprintCallable, Category = "AuroraSky|工具")
	static bool AddSocketToMesh(
		USkeletalMesh* Mesh,
		FName SocketName,
		FName BoneName,
		FVector RelativeLocation,
		FRotator RelativeRotation,
		float RelativeScale = 1.0f);

	/**
	 * 让 Target 骨架兼容 Source 骨架（= `USkeleton::AddCompatibleSkeleton`）。
	 * 加完之后 `AnimSequence->IsCompatible(Target)` 才会返回 true，
	 * 不同骨架的动画才有可能被播放（再配合 RetargetSource）。
	 */
	UFUNCTION(BlueprintCallable, Category = "AuroraSky|工具")
	static bool MakeSkeletonsCompatible(USkeleton* Target, USkeleton* Source);

	/**
	 * 给动画设置「重定向源网格」（= `UAnimSequence::SetRetargetSourceAsset`）。
	 * 引擎会用它的参考姿态把动画换算到目标骨架上。
	 */
	UFUNCTION(BlueprintCallable, Category = "AuroraSky|工具")
	static bool SetAnimRetargetSource(UAnimSequence* Anim, USkeletalMesh* SourceMesh);

	/**
	 * 把一个已有插槽的相对变换抄给另一个插槽。
	 *
	 * 用途：Manny 自带的 `HandGrip_R` 是专门给握持道具用的（朝向是作者调过的），
	 * 把它的 loc/rot/scale 抄到 `KatanaSocket` 上，就不用自己去猜握刀角度了。
	 */
	UFUNCTION(BlueprintCallable, Category = "AuroraSky|工具")
	static bool CopySocketTransform(USkeletalMesh* Mesh, FName FromSocket, FName ToSocket);

	/** 列出骨骼网格上所有插槽（名字、父骨骼） */
	UFUNCTION(BlueprintCallable, Category = "AuroraSky|工具")
	static TArray<FString> ListSockets(USkeletalMesh* Mesh);

	/** 列出骨架的所有骨骼名（按层级顺序） */
	UFUNCTION(BlueprintCallable, Category = "AuroraSky|工具")
	static TArray<FString> ListBones(USkeleton* Skeleton);

	/** 动画总帧数 / 帧率，用于算「倒数第 5 帧」 */
	UFUNCTION(BlueprintCallable, Category = "AuroraSky|工具")
	static float GetAnimFrameRate(UAnimSequence* Anim);
};
