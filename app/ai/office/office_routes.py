
from fastapi import APIRouter, Request, HTTPException, Depends

from app.auth.dependencies import require_permission
from app.ai.office.office_service import OfficeService


router = APIRouter(
    prefix="/office",
    tags=["Virtual AI Office"],
)


def get_runtime(request: Request):
    runtime = getattr(
        request.app.state,
        "ai_runtime",
        None,
    )

    if runtime is None:
        raise HTTPException(
            status_code=503,
            detail="AI runtime is not initialized.",
        )

    required_keys = OfficeService.REQUIRED_RUNTIME_KEYS

    if not isinstance(runtime, dict) or not required_keys.issubset(runtime):
        raise HTTPException(
            status_code=503,
            detail="AI runtime is not properly configured.",
        )

    return runtime


def get_office_service(request: Request):
    runtime = get_runtime(request)

    try:
        return OfficeService(runtime)
    except (TypeError, ValueError) as error:
        raise HTTPException(
            status_code=503,
            detail="Virtual Office service is unavailable.",
        ) from error


def execute_office_read(operation):
    try:
        return operation()
    except PermissionError as error:
        raise HTTPException(
            status_code=503,
            detail="Virtual Office runtime authorization failed.",
        ) from error


@router.get("/overview")
def office_overview(
    request: Request,
    current_user: dict = Depends(
        require_permission("office.read")
    ),
):
    service = get_office_service(request)
    return execute_office_read(service.get_overview)


@router.get("/agents")
def office_agents(
    request: Request,
    current_user: dict = Depends(
        require_permission("office.read")
    ),
):
    service = get_office_service(request)
    return execute_office_read(service.get_agents)


@router.get("/departments")
def office_departments(
    request: Request,
    current_user: dict = Depends(
        require_permission("office.read")
    ),
):
    service = get_office_service(request)
    return execute_office_read(service.get_departments)


@router.get("/tasks")
def office_tasks(
    request: Request,
    current_user: dict = Depends(
        require_permission("office.read")
    ),
):
    service = get_office_service(request)
    return execute_office_read(service.get_tasks)


@router.get("/health")
def office_health(
    request: Request,
    current_user: dict = Depends(
        require_permission("office.read")
    ),
):
    service = get_office_service(request)
    return execute_office_read(service.get_health)
