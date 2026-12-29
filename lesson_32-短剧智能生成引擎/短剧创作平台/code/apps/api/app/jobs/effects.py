"""把 Provider 产物原子地落到业务表。

执行器只负责生成文件与返回统一 artifact；本模块负责场次、子分镜、素材版本、
引用、当前视频指针和生成记录。所有变更与 Job 成功状态由调用方同一事务提交。
"""

import hashlib
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.resource_cascade import (
    soft_delete_scene_descendants,
    soft_delete_script_descendants,
)
from app.api.serializers import subshot_data
from app.domain.timeline import normalize_generated_timeline
from app.jobs.service import get_or_create_job, hash_request_body
from app.models.base import utcnow
from app.models.entities import (
    Asset,
    AssetVersion,
    Character,
    CharacterVariant,
    GenerationRecord,
    Job,
    Reference,
    Scene,
    Script,
    Subshot,
)
from app.models.enums import (
    AssetKind,
    DialogueType,
    ReferenceModality,
    ReferenceRole,
    ReferenceTargetType,
)
from app.domain.references import allocate_reference_alias


def _stable_id(prefix: str, *parts: Any) -> str:
    digest = hashlib.sha256(":".join(str(item) for item in parts).encode("utf-8")).hexdigest()
    return f"{prefix}_{digest[:24]}"


def _text_items(result: dict[str, Any]) -> list[dict[str, Any]]:
    items = result.get("items")
    if not isinstance(items, list):
        return []
    return [item for item in items if isinstance(item, dict)]


def _names(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    result: list[str] = []
    for item in value:
        if isinstance(item, dict):
            item = item.get("name") or item.get("id")
        text = str(item or "").strip()
        if text and text not in result:
            result.append(text)
    return result


def _next_number(db: Session, model: type, conditions: list[Any]) -> tuple[int, int]:
    rows = list(db.scalars(select(model).where(*conditions)).all())
    number = max((int(getattr(row, "number") or 0) for row in rows), default=0) + 1
    sort_order = max(
        (int(getattr(row, "sort_order") or 0) for row in rows), default=-1
    ) + 1
    return number, sort_order


def _soft_delete_scene_scripts(db: Session, scene_id: str, now: datetime) -> None:
    script_ids = list(
        db.scalars(
            select(Script.id).where(
                Script.scene_id == scene_id, Script.deleted_at.is_(None)
            )
        ).all()
    )
    for script_id in script_ids:
        soft_delete_script_descendants(db, script_id, now)
    if script_ids:
        for script in db.scalars(select(Script).where(Script.id.in_(script_ids))).all():
            if script.deleted_at is None:
                script.deleted_at = now
                script.updated_at = now
                script.revision += 1


def _apply_scene_generate(db: Session, job: Job, result: dict[str, Any]) -> dict[str, Any]:
    payload = job.payload or {}
    items = _text_items(result)
    if not items:
        return {"sceneIds": []}
    project_id = job.project_id
    if not project_id:
        return {"sceneIds": []}
    now = utcnow()
    regenerate_id = payload.get("regenerateSceneId") or payload.get("sceneId")
    regenerate = db.get(Scene, regenerate_id) if regenerate_id else None

    if regenerate is not None and regenerate.deleted_at is None:
        item = next(
            (
                row
                for row in items
                if int(row.get("number") or 0) == int(regenerate.number or 0)
            ),
            items[0],
        )
        _update_scene_from_item(regenerate, item, now)
        regenerate.revision += 1
        _soft_delete_scene_scripts(db, regenerate.id, now)
        soft_delete_scene_descendants(db, regenerate.id, now)
        db.flush()
        return {"sceneIds": [regenerate.id], "regeneratedSceneId": regenerate.id}

    if payload.get("replaceExisting"):
        old_scenes = list(
            db.scalars(
                select(Scene).where(
                    Scene.project_id == project_id, Scene.deleted_at.is_(None)
                )
            ).all()
        )
        for scene in old_scenes:
            soft_delete_scene_descendants(db, scene.id, now)
            scene.deleted_at = now
            scene.updated_at = now
            scene.revision += 1
        db.flush()

    scene_ids: list[str] = []
    start_number, start_sort = _next_number(
        db,
        Scene,
        [Scene.project_id == project_id, Scene.deleted_at.is_(None)],
    )
    # replace 已在上面软删旧场次，_next_number 会从 1 开始；追加则接续最大值。
    for position, item in enumerate(items):
        number = int(item.get("number") or start_number + position)
        sort_order = int(item.get("sortOrder") or item.get("sort_order") or number - 1)
        if not payload.get("replaceExisting") and regenerate is None:
            sort_order = start_sort + position
        scene_id = _stable_id("scn", job.id, position)
        scene = db.get(Scene, scene_id)
        if scene is None:
            scene = Scene(
                id=scene_id,
                project_id=project_id,
                number=number,
                sort_order=sort_order,
                title="",
                characters=[],
                conflict="",
                summary="",
                confirmed=False,
                revision=1,
            )
            db.add(scene)
        _update_scene_from_item(scene, item, now)
        scene.created_at = scene.created_at or now
        scene_ids.append(scene.id)
    db.flush()
    return {"sceneIds": scene_ids, "sceneCount": len(scene_ids)}


def _update_scene_from_item(scene: Scene, item: dict[str, Any], now: datetime) -> None:
    number = int(item.get("number") or scene.number or 1)
    summary = str(item.get("summary") or item.get("body") or "").strip()
    conflict = str(item.get("conflict") or summary or "当前目标受到阻碍").strip()
    title = str(item.get("title") or item.get("name") or f"第{number}场").strip()
    location = str(item.get("location") or "未指定").strip() or "未指定"
    scene.number = number
    scene.title = title[:200]
    scene.location = location[:200]
    scene.characters = _names(item.get("characters"))
    scene.conflict = conflict
    scene.summary = summary or conflict
    scene.updated_at = now


def _remap_character_references(db: Session, old_id: str, new_id: str, now: datetime) -> None:
    scripts = list(
        db.scalars(select(Script).where(Script.character_ids.like(f'%"{old_id}"%'))).all()
    )
    for script in scripts:
        ids = [new_id if value == old_id else value for value in (script.character_ids or [])]
        script.character_ids = list(dict.fromkeys(ids))
        script.revision += 1
        script.updated_at = now

    subshots = list(
        db.scalars(select(Subshot).where(Subshot.character_ids.like(f'%"{old_id}"%'))).all()
    )
    for subshot in subshots:
        if subshot.character_ids is None:
            continue
        ids = [new_id if value == old_id else value for value in subshot.character_ids]
        subshot.character_ids = list(dict.fromkeys(ids))
        subshot.revision += 1
        subshot.updated_at = now

    refs = list(
        db.scalars(select(Reference).where(Reference.character_id == old_id)).all()
    )
    for ref in refs:
        ref.character_id = new_id
        ref.revision += 1
        ref.updated_at = now

    variants = list(
        db.scalars(select(CharacterVariant).where(CharacterVariant.character_id == old_id)).all()
    )
    for variant in variants:
        variant.character_id = new_id
        variant.revision += 1
        variant.updated_at = now


def _apply_character_sync(db: Session, job: Job, result: dict[str, Any]) -> dict[str, Any]:
    project_id = job.project_id
    if not project_id:
        return {"characterIds": []}
    now = utcnow()
    existing = list(
        db.scalars(
            select(Character).where(
                Character.project_id == project_id, Character.deleted_at.is_(None)
            )
        ).all()
    )
    character_ids: list[str] = []
    merged_count = 0
    existing_by_id = {character.id: character for character in existing}

    for position, item in enumerate(_text_items(result)):
        name = str(item.get("name") or "").strip()
        if not name:
            continue
        aliases = _names(item.get("aliases"))
        match_names = {name, *aliases}
        explicit_id = str(
            item.get("characterId") or item.get("character_id") or ""
        ).strip()
        matched_by_id = existing_by_id.get(explicit_id) if explicit_id else None
        matches = (
            [matched_by_id]
            if matched_by_id is not None
            else [
                character
                for character in existing
                if character.name in match_names
                or bool(set(character.aliases or []) & match_names)
            ]
        )
        matches.sort(key=lambda row: (row.appearance_order, row.created_at, row.id))
        if matches:
            character = matches[0]
        else:
            character = Character(
                id=_stable_id("chr", project_id, name),
                project_id=project_id,
                name=name,
                aliases=[],
                description="",
                appearance_order=int(item.get("appearanceOrder") or position),
                revision=1,
            )
            db.add(character)
            existing.append(character)
            existing_by_id[character.id] = character

        for duplicate in matches[1:]:
            _remap_character_references(db, duplicate.id, character.id, now)
            if character.current_version_id is None:
                character.current_version_id = duplicate.current_version_id
            duplicate.deleted_at = now
            duplicate.updated_at = now
            duplicate.revision += 1
            merged_count += 1

        merged_aliases = list(character.aliases or [])
        for alias in aliases:
            if alias != character.name and alias not in merged_aliases:
                merged_aliases.append(alias)
        if name != character.name and name not in merged_aliases:
            merged_aliases.append(name)
        if set(merged_aliases) != set(character.aliases or []):
            character.aliases = merged_aliases
            character.revision += 1
        description = str(item.get("description") or "").strip()
        if description and not character.description:
            character.description = description
            character.revision += 1
        appearance_order = int(item.get("appearanceOrder") or position)
        if appearance_order < character.appearance_order:
            character.appearance_order = appearance_order
            character.revision += 1
        character.updated_at = now
        character_ids.append(character.id)

    db.flush()
    return {
        "characterIds": list(dict.fromkeys(character_ids)),
        "mergedCharacterCount": merged_count,
    }


def _character_ids_for_scene(db: Session, scene: Scene, raw_ids: Any) -> list[str]:
    characters = db.scalars(
        select(Character).where(
            Character.project_id == scene.project_id,
            Character.deleted_at.is_(None),
        )
    ).all()
    allowed_ids = {character.id for character in characters}
    if isinstance(raw_ids, list) and raw_ids:
        valid_ids = [
            str(value)
            for value in raw_ids
            if str(value) in allowed_ids
        ]
        if valid_ids:
            return list(dict.fromkeys(valid_ids))
    names = set(_names(scene.characters))
    if not names:
        return []
    ids: list[str] = []
    for character in characters:
        if character.name in names or set(character.aliases or []) & names:
            ids.append(character.id)
    return ids


def _apply_script_generate(db: Session, job: Job, result: dict[str, Any]) -> dict[str, Any]:
    payload = job.payload or {}
    scene = db.get(Scene, payload.get("sceneId"))
    if scene is None or scene.deleted_at is not None:
        return {"scriptIds": []}
    now = utcnow()
    script_ids: list[str] = []
    next_number, next_sort = _next_number(
        db,
        Script,
        [Script.scene_id == scene.id, Script.deleted_at.is_(None)],
    )
    for position, item in enumerate(_text_items(result)):
        script_id = _stable_id("scr", job.id, position)
        script = db.get(Script, script_id)
        is_new = script is None
        if script is None:
            script = Script(
                id=script_id,
                scene_id=scene.id,
                number=next_number + position,
                sort_order=next_sort + position,
                content="",
                total_duration=0.0,
                character_ids=[],
                locked=False,
                revision=1,
            )
            db.add(script)
        script.content = str(item.get("content") or payload.get("input") or "").strip()
        script.style = item.get("style")
        script.lighting = item.get("lighting")
        script.color_tone = item.get("colorTone") or item.get("color_tone")
        script.sound_effect = item.get("soundEffect") or item.get("sound_effect")
        script.negative_prompt = item.get("negativePrompt") or item.get("negative_prompt")
        raw_duration = (
            item.get("targetDuration")
            or item.get("target_duration")
            or 9.0
        )
        try:
            duration = float(raw_duration)
        except (TypeError, ValueError):
            duration = 9.0
        script.target_duration = round(min(30.0, max(4.0, duration)), 3)
        script.character_ids = _character_ids_for_scene(
            db, scene, item.get("characterIds") or item.get("character_ids")
        )
        script.updated_at = now
        if not is_new:
            script.revision += 1
        script_ids.append(script.id)
    db.flush()
    return {"scriptIds": script_ids, "scriptCount": len(script_ids), "scriptId": script_ids[0] if script_ids else None}


def _dialogue_type(value: Any) -> DialogueType:
    try:
        return DialogueType(str(value or "none"))
    except ValueError:
        return DialogueType.NONE


def _create_auto_keyframe_jobs(
    db: Session, job: Job, script: Script, subshots: list[Subshot]
) -> list[str]:
    payload = job.payload or {}
    if not payload.get("generateFirstFrames", True):
        return []
    job_ids: list[str] = []
    for subshot in subshots:
        child_payload: dict[str, Any] = {
            "projectId": job.project_id,
            "scriptId": script.id,
            "subshotId": subshot.id,
            "objectId": subshot.id,
            "subshot": subshot_data(subshot, db, script=script),
            "prompt": subshot.image_prompt,
            "isFirst": True,
            "referenceIds": [],
            "count": 1,
            "useFixture": payload.get("useFixture", False),
            "sourceJobId": job.id,
            "params": {"isFirst": True, "count": 1},
        }
        if payload.get("mockFault"):
            child_payload["mockFault"] = payload["mockFault"]
        key = f"auto-first:{job.id}:{subshot.id}"
        child, _created = get_or_create_job(
            db,
            job_type="keyframe.generate",
            payload=child_payload,
            idempotency_key=key,
            project_id=job.project_id,
            estimated_points=1,
            request_fingerprint={
                "route": "keyframe.generate",
                "objectId": subshot.id,
                "body": {"isFirst": True, "count": 1, "auto": True},
            },
            commit=False,
        )
        job_ids.append(child.id)
    return job_ids


def _apply_script_split(db: Session, job: Job, result: dict[str, Any]) -> dict[str, Any]:
    payload = job.payload or {}
    script = db.get(Script, payload.get("scriptId"))
    if script is None or script.deleted_at is not None:
        return {"subshotIds": []}
    items = _text_items(result)
    if not items:
        return {"subshotIds": []}
    now = utcnow()
    mode = payload.get("mode") or "replace"
    existing = list(
        db.scalars(
            select(Subshot).where(
                Subshot.script_id == script.id, Subshot.deleted_at.is_(None)
            ).order_by(Subshot.sort_order, Subshot.number)
        ).all()
    )
    cursor = 0.0
    next_number = 1
    next_sort = 0
    if mode == "replace":
        old_ids = [item.id for item in existing]
        if old_ids:
            soft_delete_script_descendants(db, script.id, now)
            for item in existing:
                item.deleted_at = now
                item.updated_at = now
                item.revision += 1
        db.flush()
    elif existing:
        last = existing[-1]
        cursor = float(last.end or 0.0)
        next_number = max(item.number for item in existing) + 1
        next_sort = max(item.sort_order for item in existing) + 1

    try:
        batch_target = float(
            payload.get("targetDuration") or script.target_duration or 9.0
        )
    except (TypeError, ValueError):
        batch_target = 9.0
    timings = normalize_generated_timeline(
        items,
        target_duration=max(0.1, batch_target),
    )
    scene = db.get(Scene, script.scene_id)
    allowed_character_ids = {
        character.id
        for character in (
            db.scalars(
                select(Character).where(
                    Character.project_id == scene.project_id,
                    Character.deleted_at.is_(None),
                )
            ).all()
            if scene is not None
            else []
        )
    }
    created: list[Subshot] = []
    for position, item in enumerate(items):
        timing = timings[position]
        start = cursor + timing["start"] if mode == "append" else timing["start"]
        end = cursor + timing["end"] if mode == "append" else timing["end"]
        subshot_id = _stable_id("sub", job.id, position)
        subshot = db.get(Subshot, subshot_id)
        if subshot is None:
            subshot = Subshot(
                id=subshot_id,
                script_id=script.id,
                number=next_number + position,
                sort_order=next_sort + position,
                start=start,
                end=end,
                duration=round(end - start, 3),
                description="",
                dialogue_type=DialogueType.NONE,
                dialogue="",
                character_ids=None,
                image_prompt="",
                revision=1,
            )
            db.add(subshot)
        subshot.number = next_number + position
        subshot.sort_order = next_sort + position
        subshot.start = round(start, 3)
        subshot.end = round(end, 3)
        subshot.duration = round(end - start, 3)
        subshot.description = str(
            item.get("description") or item.get("imagePrompt") or "连续镜头"
        )
        subshot.dialogue_type = _dialogue_type(item.get("dialogueType"))
        subshot.dialogue = str(item.get("dialogue") or "")
        raw_character_ids = item.get("characterIds")
        if raw_character_ids is None:
            subshot.character_ids = None
        elif isinstance(raw_character_ids, list):
            valid_ids = [
                str(value)
                for value in raw_character_ids
                if str(value) in allowed_character_ids
            ]
            subshot.character_ids = (
                list(dict.fromkeys(valid_ids))
                if valid_ids or not raw_character_ids
                else None
            )
        else:
            subshot.character_ids = None
        subshot.shot_size = item.get("shotSize") or item.get("shot_size")
        subshot.camera_angle = item.get("cameraAngle") or item.get("camera_angle")
        subshot.camera_move = item.get("cameraMove") or item.get("camera_move")
        subshot.shot_type = item.get("shotType") or item.get("shot_type")
        subshot.image_prompt = str(
            item.get("imagePrompt") or item.get("description") or subshot.description
        )
        subshot.updated_at = now
        created.append(subshot)

    db.flush()
    all_active = list(
        db.scalars(
            select(Subshot).where(
                Subshot.script_id == script.id, Subshot.deleted_at.is_(None)
            )
        ).all()
    )
    script.total_duration = round(max((item.end for item in all_active), default=0.0), 3)
    script.revision += 1
    script.updated_at = now
    db.flush()

    first_frame_job_ids = _create_auto_keyframe_jobs(db, job, script, created)
    return {
        "subshotIds": [item.id for item in created],
        "voidedSubshotCount": payload.get("voidedSubshotCount", 0),
        "firstFrameJobIds": first_frame_job_ids,
        "totalDuration": script.total_duration,
    }


def _ensure_generation_record(
    db: Session,
    job: Job,
    result: dict[str, Any],
    *,
    script_id: str | None = None,
    subshot_id: str | None = None,
) -> GenerationRecord | None:
    if not job.project_id:
        return None
    record = db.scalar(
        select(GenerationRecord).where(GenerationRecord.job_id == job.id)
    )
    payload = job.payload or {}
    script_id = script_id or payload.get("scriptId")
    subshot_id = subshot_id or payload.get("subshotId")
    actual_points = int(
        result.get("actualPoints")
        or result.get("points")
        or job.estimated_points
        or 0
    )
    if record is None:
        record = GenerationRecord(
            project_id=job.project_id,
            script_id=script_id,
            subshot_id=subshot_id,
            job_id=job.id,
            task_type=job.job_type,
            input_hash=job.request_hash or hash_request_body(payload),
            input_snapshot=payload,
            effective_references=payload.get("effectiveReferences")
            or payload.get("references")
            or [],
            params=payload.get("params") or {},
            warnings=list(payload.get("warnings") or result.get("warnings") or []),
            estimated_points=job.estimated_points or 0,
            revision=1,
        )
        db.add(record)
    if script_id:
        record.script_id = script_id
    if subshot_id:
        record.subshot_id = subshot_id
    record.actual_points = actual_points
    record.result = result
    record.warnings = list(
        dict.fromkeys(
            [*(payload.get("warnings") or []), *(result.get("warnings") or [])]
        )
    )
    record.updated_at = utcnow()
    db.flush()
    return record


def _next_version_no(db: Session, asset_id: str) -> int:
    rows = db.scalars(
        select(AssetVersion.version_no).where(AssetVersion.asset_id == asset_id)
    ).all()
    return max(rows, default=0) + 1


def _mount_keyframe_reference(
    db: Session, subshot: Subshot, version: AssetVersion, is_first: bool, now: datetime
) -> None:
    if is_first:
        old_first = db.scalar(
            select(Reference).where(
                Reference.target_type == ReferenceTargetType.SUBSHOT,
                Reference.target_id == subshot.id,
                Reference.role == ReferenceRole.KEYFRAME,
                Reference.is_first.is_(True),
                Reference.deleted_at.is_(None),
            )
        )
        if old_first is not None:
            old_first.deleted_at = now
            old_first.updated_at = now
            old_first.revision += 1
            db.flush()

    all_refs = list(
        db.scalars(
            select(Reference).where(
                Reference.target_type == ReferenceTargetType.SUBSHOT,
                Reference.target_id == subshot.id,
            )
        ).all()
    )
    ref_no, alias = allocate_reference_alias(all_refs, ReferenceModality.IMAGE)
    db.add(
        Reference(
            target_type=ReferenceTargetType.SUBSHOT,
            target_id=subshot.id,
            asset_id=version.asset_id,
            asset_version_id=version.id,
            character_id=None,
            role=ReferenceRole.KEYFRAME,
            modality=ReferenceModality.IMAGE,
            ref_no=ref_no,
            alias=alias,
            is_first=is_first,
            revision=1,
        )
    )
    subshot.revision += 1
    subshot.updated_at = now
    db.flush()


def _apply_artifacts(
    db: Session,
    job: Job,
    result: dict[str, Any],
    record: GenerationRecord | None,
) -> dict[str, Any]:
    artifacts = result.get("artifacts")
    if not isinstance(artifacts, list) or not artifacts:
        return {}
    payload = job.payload or {}
    project_id = job.project_id
    if not project_id:
        return {}

    first = artifacts[0] if isinstance(artifacts[0], dict) else {}
    kind_value = str(first.get("kind") or "image")
    try:
        kind = AssetKind(kind_value)
    except ValueError:
        kind = AssetKind.IMAGE
    target_id = (
        payload.get("characterId")
        or payload.get("subshotId")
        or payload.get("scriptId")
        or payload.get("sceneId")
        or job.id
    )
    asset_id = _stable_id("ast", job.id, kind.value, target_id)
    character = None
    subshot = None
    script = None
    if job.job_type == "portrait.generate":
        character = db.get(Character, payload.get("characterId"))
        if character is not None:
            # 同一角色的多批定妆候选必须进入同一素材版本栈，而不是每批新建素材。
            existing_portrait = db.scalar(
                select(Asset)
                .where(
                    Asset.project_id == project_id,
                    Asset.kind == AssetKind.IMAGE,
                    Asset.deleted_at.is_(None),
                    Asset.tags.like('%"portrait"%'),
                    Asset.tags.like(f'%"character:{character.id}"%'),
                )
                .order_by(Asset.created_at)
            )
            if existing_portrait is not None:
                asset_id = existing_portrait.id

    asset = db.get(Asset, asset_id)
    now = utcnow()
    source = "generated"
    first_metadata = first.get("metadata") if isinstance(first.get("metadata"), dict) else {}
    if first_metadata.get("source") in {"fixture", "generated", "uploaded"}:
        source = str(first_metadata["source"])

    tags = [source, job.job_type]
    description = ""
    if job.job_type == "portrait.generate":
        if character is not None:
            tags.extend(["portrait", f"character:{character.id}"])
            description = f"{character.name}的定妆候选"
    elif job.job_type == "keyframe.generate":
        subshot = db.get(Subshot, payload.get("subshotId"))
        is_first = bool(payload.get("isFirst", True))
        tags.extend(
            [
                "keyframe",
                f"subshot:{payload.get('subshotId')}",
                "first-frame" if is_first else "reference-frame",
            ]
        )
        if subshot is not None:
            description = subshot.image_prompt or subshot.description
            script = db.get(Script, subshot.script_id)
            if script is not None:
                tags.append(f"script:{script.id}")
    elif job.job_type == "video.generate":
        script = db.get(Script, payload.get("scriptId"))
        tags.extend(["video", f"script:{payload.get('scriptId')}"])
        if script is not None:
            description = script.content[:500]

    if asset is None:
        asset = Asset(
            id=asset_id,
            project_id=project_id,
            kind=kind,
            source=source,
            original_name=first.get("originalName"),
            description=description,
            tags=list(dict.fromkeys(tags)),
            revision=1,
        )
        db.add(asset)
    else:
        asset.deleted_at = None
        asset.description = description or asset.description
        asset.tags = list(dict.fromkeys([*(asset.tags or []), *tags]))
        asset.updated_at = now
        asset.revision += 1
    db.flush()

    version_ids: list[str] = []
    created_versions: list[AssetVersion] = []
    next_version = _next_version_no(db, asset.id)
    for position, raw_artifact in enumerate(artifacts):
        if not isinstance(raw_artifact, dict):
            continue
        version_no = next_version + position
        version_id = _stable_id("avr", asset.id, job.id, position)
        version = db.get(AssetVersion, version_id)
        if version is None:
            version = AssetVersion(
                id=version_id,
                asset_id=asset.id,
                version_no=version_no,
                storage_key=str(
                    raw_artifact.get("storageKey") or raw_artifact.get("storagePath") or ""
                ),
                revision=1,
                provider_metadata={},
            )
            db.add(version)
        version.thumbnail_key = raw_artifact.get("thumbnailKey")
        version.mime_type = raw_artifact.get("mimeType")
        version.width = raw_artifact.get("width")
        version.height = raw_artifact.get("height")
        version.duration = raw_artifact.get("duration")
        version.size_bytes = raw_artifact.get("sizeBytes")
        version.checksum = raw_artifact.get("checksum")
        version.provider_response_digest = raw_artifact.get("providerResponseDigest")
        version.provider_metadata = {
            **(raw_artifact.get("metadata") or {}),
            "jobId": job.id,
            "provider": result.get("provider"),
            "mode": result.get("mode"),
        }
        version.generation_record_id = record.id if record is not None else None
        version.updated_at = now
        created_versions.append(version)
        version_ids.append(version.id)
    db.flush()

    if created_versions and job.job_type == "keyframe.generate" and subshot is not None:
        _mount_keyframe_reference(
            db,
            subshot,
            created_versions[0],
            bool(payload.get("isFirst", True)),
            now,
        )
    if created_versions and job.job_type == "video.generate" and script is not None:
        script.current_video_version_id = created_versions[0].id
        script.revision += 1
        script.updated_at = now
        db.flush()

    return {
        "assetId": asset.id,
        "assetVersionIds": version_ids,
        "currentVersionId": version_ids[0] if version_ids else None,
        "thumbnailVersionId": version_ids[0] if version_ids else None,
    }


def apply_job_effects(
    db: Session, job: Job, result: dict[str, Any]
) -> dict[str, Any]:
    """按任务类型更新业务资源；返回需要合并进 Job.result 的定位字段。"""

    additions: dict[str, Any] = {}
    script_id: str | None = None
    subshot_id: str | None = None
    if job.job_type == "scene.generate":
        additions.update(_apply_scene_generate(db, job, result))
    elif job.job_type == "character.sync":
        additions.update(_apply_character_sync(db, job, result))
    elif job.job_type == "script.generate":
        additions.update(_apply_script_generate(db, job, result))
        script_id = additions.get("scriptId")
    elif job.job_type == "script.split":
        additions.update(_apply_script_split(db, job, result))
        script_id = (job.payload or {}).get("scriptId")
    elif job.job_type == "keyframe.generate":
        subshot_id = (job.payload or {}).get("subshotId")
        script_id = (job.payload or {}).get("scriptId")

    record = _ensure_generation_record(
        db,
        job,
        result,
        script_id=script_id,
        subshot_id=subshot_id,
    )
    artifact_additions = _apply_artifacts(db, job, result, record)
    additions.update(artifact_additions)
    if record is not None:
        final_result = {**result, **additions}
        record.result = final_result
        if artifact_additions.get("assetVersionIds"):
            record.effective_references = list(
                (job.payload or {}).get("effectiveReferences")
                or (job.payload or {}).get("references")
                or []
            )
    return additions
