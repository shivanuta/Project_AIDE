
from fastapi import APIRouter, Request, HTTPException, Depends

from app.auth.dependencies import require_permission

from app.ai.monitoring.incident_manager import (
    list_incidents,
    acknowledge_incident,
    resolve_incident,
)

router = APIRouter(
    prefix="/supervisor",
    tags=["Supervisor"],
)


def get_runtime(request: Request):
    runtime = getattr(request.app.state, "ai_runtime", None)

    if runtime is None:
        raise HTTPException(
            status_code=503,
            detail="AI runtime is not initialized.",
        )

    required_keys = {
        "monitoring_engine",
        "supervisor",
        "authorization",
    }

    if not required_keys.issubset(runtime):
        raise HTTPException(
            status_code=503,
            detail="AI runtime is not properly configured.",
        )

    return runtime


def get_engine(request: Request):
    runtime = get_runtime(request)
    return runtime["monitoring_engine"]


@router.get("/status")
def supervisor_status(
    request: Request,
    current_user: dict = Depends(
        require_permission("supervisor.read")
    ),
):
    engine = get_engine(request)
    return engine.get_status()


@router.post("/start")
def start_supervisor(
    request: Request,
    current_user: dict = Depends(
        require_permission("supervisor.manage")
    ),
):
    engine = get_engine(request)
    started = engine.start()

    return {
        "message": (
            "Supervisor monitoring started."
            if started
            else "Supervisor monitoring is already running."
        ),
        "started": started,
        "status": engine.get_status(),
    }


@router.post("/stop")
def stop_supervisor(
    request: Request,
    current_user: dict = Depends(
        require_permission("supervisor.manage")
    ),
):
    engine = get_engine(request)
    stopped = engine.stop()

    if not stopped and engine.get_status()["running"]:
        raise HTTPException(
            status_code=504,
            detail="Monitoring thread did not stop within the timeout.",
        )

    return {
        "message": (
            "Supervisor monitoring stopped."
            if stopped
            else "Supervisor monitoring was already stopped."
        ),
        "stopped": stopped,
        "status": engine.get_status(),
    }


@router.get("/incidents")
def supervisor_incidents(
    request: Request,
    status: str | None = None,
    current_user: dict = Depends(
        require_permission("supervisor.read")
    ),
):
    runtime = get_runtime(request)

    try:
        incidents = list_incidents(
            actor=runtime["supervisor"],
            authorization=runtime["authorization"],
            status=status,
        )

        return {
            "total_incidents": len(incidents),
            "status_filter": status,
            "incidents": incidents,
        }

    except ValueError as error:
        raise HTTPException(
            status_code=400,
            detail=str(error),
        )


@router.patch("/incidents/{incident_id}/acknowledge")
def acknowledge_supervisor_incident(
    incident_id: str,
    request: Request,
    current_user: dict = Depends(
        require_permission("incidents.manage")
    ),
):
    runtime = get_runtime(request)

    try:
        result = acknowledge_incident(
            incident_id,
            actor=runtime["supervisor"],
            authorization=runtime["authorization"],
        )

    except ValueError as error:
        raise HTTPException(
            status_code=400,
            detail=str(error),
        )

    if result is None:
        raise HTTPException(
            status_code=404,
            detail="Incident not found or cannot be acknowledged.",
        )

    return {
        "message": "Incident acknowledged successfully.",
        "incident": result,
    }


@router.patch("/incidents/{incident_id}/resolve")
def resolve_supervisor_incident(
    incident_id: str,
    request: Request,
    current_user: dict = Depends(
        require_permission("incidents.manage")
    ),
):
    runtime = get_runtime(request)

    try:
        result = resolve_incident(
            incident_id,
            actor=runtime["supervisor"],
            authorization=runtime["authorization"],
        )

    except ValueError as error:
        raise HTTPException(
            status_code=400,
            detail=str(error),
        )

    if result is None:
        raise HTTPException(
            status_code=404,
            detail="Incident not found or already resolved.",
        )

    return {
        "message": "Incident resolved successfully.",
        "incident": result,
    }