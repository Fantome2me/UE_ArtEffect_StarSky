// Copyright Epic Games, Inc. All Rights Reserved.

#include "AuroraSky/AuroraSkyEditorUtils.h"

#include "Animation/AnimSequence.h"
#include "Animation/Skeleton.h"
#include "Engine/SkeletalMesh.h"
#include "Engine/SkeletalMeshSocket.h"
#include "UE_ArtEffect_StarSky.h"

bool UAuroraSkyEditorUtils::AddSocketToMesh(
	USkeletalMesh* Mesh,
	FName SocketName,
	FName BoneName,
	FVector RelativeLocation,
	FRotator RelativeRotation,
	float RelativeScale)
{
	if (!Mesh || SocketName.IsNone() || BoneName.IsNone())
	{
		return false;
	}

	// 骨骼必须存在，否则插槽挂不上去
	const FReferenceSkeleton& RefSkeleton = Mesh->GetRefSkeleton();
	if (RefSkeleton.FindBoneIndex(BoneName) == INDEX_NONE)
	{
		UE_LOG(LogUE_ArtEffect_StarSky, Error,
			TEXT("[AuroraSky] AddSocket: bone '%s' not found on mesh '%s'."),
			*BoneName.ToString(), *Mesh->GetName());
		return false;
	}

	// 已经存在就原地更新，避免重复插槽（FindSocket 会同时查网格与骨架上的插槽）
	USkeletalMeshSocket* Socket = Mesh->FindSocket(SocketName);
	bool bNewSocket = false;
	if (!Socket)
	{
		Socket = NewObject<USkeletalMeshSocket>(Mesh);
		if (!Socket)
		{
			return false;
		}
		Socket->SocketName = SocketName;
		bNewSocket = true;
	}

	Socket->BoneName = BoneName;
	Socket->RelativeLocation = RelativeLocation;
	Socket->RelativeRotation = RelativeRotation;
	Socket->RelativeScale = FVector(RelativeScale);

	if (bNewSocket)
	{
		// bAddToSkeleton = true：同时写进骨架，运行时任何用这套骨架的网格都能用
		Mesh->AddSocket(Socket, /*bAddToSkeleton=*/true);
	}

	Socket->Modify();
	Mesh->Modify();
	Mesh->MarkPackageDirty();

	UE_LOG(LogUE_ArtEffect_StarSky, Log,
		TEXT("[AuroraSky] AddSocket: '%s' -> bone '%s' (%s), loc=%s rot=%s scale=%.3f"),
		*SocketName.ToString(), *BoneName.ToString(),
		bNewSocket ? TEXT("new") : TEXT("updated"),
		*RelativeLocation.ToCompactString(), *RelativeRotation.ToCompactString(), RelativeScale);
	return true;
}

bool UAuroraSkyEditorUtils::MakeSkeletonsCompatible(USkeleton* Target, USkeleton* Source)
{
	if (!Target || !Source || Target == Source)
	{
		return false;
	}

	Target->AddCompatibleSkeleton(Source);
	Target->Modify();
	Target->MarkPackageDirty();

	UE_LOG(LogUE_ArtEffect_StarSky, Log,
		TEXT("[AuroraSky] SkeletonCompat: '%s' now compatible with '%s'."),
		*Target->GetName(), *Source->GetName());
	return true;
}

bool UAuroraSkyEditorUtils::SetAnimRetargetSource(UAnimSequence* Anim, USkeletalMesh* SourceMesh)
{
	if (!Anim || !SourceMesh)
	{
		return false;
	}

	Anim->SetRetargetSourceAsset(SourceMesh);
	Anim->Modify();
	Anim->MarkPackageDirty();

	UE_LOG(LogUE_ArtEffect_StarSky, Log,
		TEXT("[AuroraSky] RetargetSource: '%s' <- '%s'."),
		*Anim->GetName(), *SourceMesh->GetName());
	return true;
}

bool UAuroraSkyEditorUtils::CopySocketTransform(USkeletalMesh* Mesh, FName FromSocket, FName ToSocket)
{
	if (!Mesh || FromSocket.IsNone() || ToSocket.IsNone())
	{
		return false;
	}

	USkeletalMeshSocket* From = Mesh->FindSocket(FromSocket);
	USkeletalMeshSocket* To = Mesh->FindSocket(ToSocket);
	if (!From || !To)
	{
		UE_LOG(LogUE_ArtEffect_StarSky, Error,
			TEXT("[AuroraSky] CopySocket: '%s' or '%s' not found."),
			*FromSocket.ToString(), *ToSocket.ToString());
		return false;
	}

	To->RelativeLocation = From->RelativeLocation;
	To->RelativeRotation = From->RelativeRotation;
	To->RelativeScale = From->RelativeScale;

	To->Modify();
	Mesh->Modify();
	Mesh->MarkPackageDirty();

	UE_LOG(LogUE_ArtEffect_StarSky, Log,
		TEXT("[AuroraSky] CopySocket: '%s' -> '%s' (loc=%s rot=%s scale=%s)."),
		*FromSocket.ToString(), *ToSocket.ToString(),
		*From->RelativeLocation.ToCompactString(),
		*From->RelativeRotation.ToCompactString(),
		*From->RelativeScale.ToCompactString());
	return true;
}

TArray<FString> UAuroraSkyEditorUtils::ListSockets(USkeletalMesh* Mesh)
{
	TArray<FString> Result;
	if (!Mesh)
	{
		return Result;
	}

	const int32 Num = Mesh->NumSockets();
	for (int32 Index = 0; Index < Num; ++Index)
	{
		if (const USkeletalMeshSocket* Socket = Mesh->GetSocketByIndex(Index))
		{
			Result.Add(FString::Printf(TEXT("%s -> %s"), *Socket->SocketName.ToString(), *Socket->BoneName.ToString()));
		}
	}
	return Result;
}

TArray<FString> UAuroraSkyEditorUtils::ListBones(USkeleton* Skeleton)
{
	TArray<FString> Result;
	if (!Skeleton)
	{
		return Result;
	}

	const FReferenceSkeleton& RefSkeleton = Skeleton->GetReferenceSkeleton();
	const int32 Num = RefSkeleton.GetNum();
	for (int32 Index = 0; Index < Num; ++Index)
	{
		Result.Add(RefSkeleton.GetBoneName(Index).ToString());
	}
	return Result;
}

float UAuroraSkyEditorUtils::GetAnimFrameRate(UAnimSequence* Anim)
{
	if (!Anim)
	{
		return 0.0f;
	}

	// 帧率 = (采样帧数 - 1) / 时长。比直接取 FrameRate 更稳，也不受版本差异影响。
	const int32 NumKeys = Anim->GetNumberOfSampledKeys();
	const double Length = Anim->GetPlayLength();
	if (NumKeys > 1 && Length > KINDA_SMALL_NUMBER)
	{
		return static_cast<float>((NumKeys - 1) / Length);
	}
	return 30.0f;
}
