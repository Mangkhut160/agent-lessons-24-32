from fastapi import APIRouter, Depends
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.api.serializers import project_data, scene_data
from app.domain.errors import DomainError, not_found
from app.models.base import utcnow
from app.models.entities import Project, Scene
from app.models.enums import ErrorCode
from app.schemas.common import ApiResponse
from app.schemas.project import ProjectCreate, ProjectOut, ProjectUpdate
from app.schemas.scene import SceneCreate, SceneOut

router = APIRouter(tags=["projects"])


def get_active_project(db: Session, project_id: str) -> Project:
    project = db.scalar(
        select(Project).where(
            Project.id == project_id,
            Project.deleted_at.is_(None),
        )
    )
    if project is None:
        raise not_found("项目", project_id)
    return project


@router.get("/projects", response_model=ApiResponse[list[ProjectOut]])
def list_projects(db: Session = Depends(get_db)) -> dict:
    projects = db.scalars(
        select(Project)
        .where(Project.deleted_at.is_(None))
        .order_by(Project.created_at.desc(), Project.id.desc())
    ).all()
    return {"data": [project_data(project, db) for project in projects], "message": "ok"}


@router.post("/projects", response_model=ApiResponse[ProjectOut])
def create_project(payload: ProjectCreate, db: Session = Depends(get_db)) -> dict:
    project = Project(**payload.model_dump())
    db.add(project)
    db.commit()
    return {"data": project_data(project), "message": "项目已创建"}


@router.get("/projects/{project_id}", response_model=ApiResponse[ProjectOut])
def get_project(project_id: str, db: Session = Depends(get_db)) -> dict:
    project = get_active_project(db, project_id)
    return {"data": project_data(project, db), "message": "ok"}


@router.patch("/projects/{project_id}", response_model=ApiResponse[ProjectOut])
def patch_project(
    project_id: str,
    payload: ProjectUpdate,
    db: Session = Depends(get_db),
) -> dict:
    project = get_active_project(db, project_id)
    expected_revision = payload.revision

    if project.revision != expected_revision:
        raise DomainError(
            ErrorCode.REVISION_CONFLICT,
            "项目已被其他操作更新，请基于最新版本修改",
            current=project_data(project, db),
        )

    changes = payload.model_dump(exclude_unset=True)
    changes.pop("revision", None)
    now = utcnow()

    # CAS 更新保证并发保存时只有一个旧 revision 能成功，失败后回读最新资源。
    result = db.execute(
        update(Project)
        .where(
            Project.id == project_id,
            Project.revision == expected_revision,
            Project.deleted_at.is_(None),
        )
        .values(
            **changes,
            revision=expected_revision + 1,
            updated_at=now,
        )
    )
    if result.rowcount != 1:
        db.rollback()
        latest = get_active_project(db, project_id)
        raise DomainError(
            ErrorCode.REVISION_CONFLICT,
            "项目已被其他操作更新，请基于最新版本修改",
            current=project_data(latest, db),
        )

    db.commit()
    db.expire_all()
    latest = get_active_project(db, project_id)
    return {"data": project_data(latest, db), "message": "项目已保存"}


@router.get(
    "/projects/{project_id}/scenes",
    response_model=ApiResponse[list[SceneOut]],
)
def list_scenes(project_id: str, db: Session = Depends(get_db)) -> dict:
    get_active_project(db, project_id)
    scenes = db.scalars(
        select(Scene)
        .where(Scene.project_id == project_id, Scene.deleted_at.is_(None))
        .order_by(Scene.sort_order.asc(), Scene.number.asc(), Scene.id.asc())
    ).all()
    return {"data": [scene_data(scene) for scene in scenes], "message": "ok"}


@router.post(
    "/projects/{project_id}/scenes",
    response_model=ApiResponse[SceneOut],
)
def create_scene(
    project_id: str,
    payload: SceneCreate,
    db: Session = Depends(get_db),
) -> dict:
    get_active_project(db, project_id)

    max_sort_order = db.scalar(
        select(func.max(Scene.sort_order)).where(
            Scene.project_id == project_id,
            Scene.deleted_at.is_(None),
        )
    )
    max_number = db.scalar(
        select(func.max(Scene.number)).where(
            Scene.project_id == project_id,
            Scene.deleted_at.is_(None),
        )
    )
    sort_order = int(max_sort_order if max_sort_order is not None else -1) + 1
    number = payload.number if payload.number is not None else int(max_number or 0) + 1

    scene = Scene(
        project_id=project_id,
        number=number,
        sort_order=sort_order,
        title=payload.title,
        location=payload.location,
        characters=payload.characters,
        conflict=payload.conflict,
        summary=payload.summary,
        confirmed=False,
    )
    db.add(scene)
    db.commit()
    return {"data": scene_data(scene), "message": "场次已创建"}
