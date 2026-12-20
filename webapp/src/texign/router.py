"""The app's side of a queued build: its state for the Export window and the finished file."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse

from .. import explorer_files
from ..deps import get_db
from . import jobs

router = APIRouter(prefix="/documents", tags=["texign"])


def _job(conn, job_id: str) -> dict:
    job = jobs.get(conn, job_id)
    if job is None:
        raise HTTPException(404, "No such build")
    return job


@router.get("/jobs/{job_id}")
def job_state(job_id: str, conn=Depends(get_db)):
    job = _job(conn, job_id)
    return {"state": job["state"], "error": job["error"], "file": job["file"], "checks": job.get("checks"), "stage": job.get("stage") or "",
            "ahead": jobs.ahead(conn, job)}


@router.get("/jobs/{job_id}/file")
def job_file(job_id: str, conn=Depends(get_db)):
    path = explorer_files.resolve(conn, _job(conn, job_id)["file"] or "..")
    if path is None or not path.is_file():
        raise HTTPException(404, "The file is no longer there")
    return FileResponse(path, filename=path.name)
