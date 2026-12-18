"""Administration section - MVC: controllers here, Jinja2 views in templates/admin, models in models.py."""
import logging

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from ..admin_resources import RESOURCES, Resource, input_value, parse_form
from ..container import Container
from ..deps import (
    check_csrf, get_activity_repository, get_container, get_db, get_ingestion_service, require_admin,
)
from ..models import User
from ..repositories import ActivityRepository, GenericRepository, UserRepository
from ..services.crud import CrudService
from ..services.errors import NotFound, ValidationFailed
from ..services.ingestion import IngestionService
from ..templating import flash, render

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/admin", include_in_schema=False, dependencies=[Depends(require_admin)])
PAGE_SIZE = 20


def get_resource(key: str) -> Resource:
    resource = RESOURCES.get(key)
    if resource is None:
        raise HTTPException(status_code=404, detail="Unknown section.")
    return resource


def crud_for(resource: Resource, db: Session, container: Container) -> CrudService:
    return CrudService(GenericRepository(db, resource.model), resource.entity, container.bus, resource.order_by)


def fk_options(resource: Resource, db: Session) -> dict[str, list[tuple[int, str]]]:
    options: dict[str, list[tuple[int, str]]] = {}
    for field in resource.fields:
        if field.kind == "select" and field.fk:
            target = RESOURCES[field.fk]
            rows = GenericRepository(db, target.model).list(limit=500, order_by=target.order_by)
            options[field.name] = [(row.id, str(getattr(row, target.display))) for row in rows]
    return options


def form_values(resource: Resource, entity, submitted: dict | None) -> dict[str, str]:
    if submitted is not None:
        return {f.name: submitted.get(f.name, "") for f in resource.fields}
    return {f.name: input_value(f, entity) for f in resource.fields}


# ----------------------------------------------------------------------- dashboard
@router.get("")
def dashboard(request: Request, user: User = Depends(require_admin), db: Session = Depends(get_db),
              container: Container = Depends(get_container),
              activity: ActivityRepository = Depends(get_activity_repository)):
    counts = [(r.title, r.key, GenericRepository(db, r.model).count(),
               GenericRepository(db, r.model).count(only_deleted=True)) for r in RESOURCES.values()]
    last_syncs = {kind: activity.last_of_type(name) for kind, name in
                  (("News", "NewsIngested"), ("Economic calendar", "EconomicEventsSynced"),
                   ("Earnings", "EarningsSynced"))}
    return render(request, "admin/dashboard.html", user, active="admin", counts=counts,
                  users=UserRepository(db).count(), last_syncs=last_syncs, recent=activity.recent(15),
                  cache=container.cache.stats(), finnhub=container.finnhub_provider is not None)


@router.post("/sync/{kind}")
async def run_sync(kind: str, request: Request, ingestion: IngestionService = Depends(get_ingestion_service)):
    form = await request.form()
    check_csrf(request, form.get("csrf_token"))
    actions = {"news": ingestion.sync_news, "economic": ingestion.sync_economic,
               "earnings": ingestion.sync_earnings, "all": ingestion.sync_all}
    if kind not in actions:
        raise HTTPException(status_code=404, detail="Unknown synchronisation.")
    outcome = actions[kind]()
    results = outcome if isinstance(outcome, list) else [outcome]
    for result in results:
        flash(request, result.summary(), "warn" if result.errors else "ok")
    return RedirectResponse("/admin", status_code=303)


# ----------------------------------------------------------------------- CRUD
@router.get("/{key}")
def list_view(key: str, request: Request, page: int = 1, trash: bool = False,
              user: User = Depends(require_admin), db: Session = Depends(get_db),
              container: Container = Depends(get_container)):
    resource = get_resource(key)
    total, rows = crud_for(resource, db, container).list(page, PAGE_SIZE, trash)
    return render(request, "admin/list.html", user, active="admin", resource=resource, rows=rows, total=total,
                  page=max(page, 1), pages=max((total + PAGE_SIZE - 1) // PAGE_SIZE, 1), trash=trash)


@router.get("/{key}/new")
def new_view(key: str, request: Request, user: User = Depends(require_admin), db: Session = Depends(get_db)):
    resource = get_resource(key)
    return render(request, "admin/form.html", user, active="admin", resource=resource, entity=None,
                  values=form_values(resource, None, None), errors={}, options=fk_options(resource, db))


@router.post("/{key}/new")
async def create_action(key: str, request: Request, user: User = Depends(require_admin),
                        db: Session = Depends(get_db), container: Container = Depends(get_container)):
    resource = get_resource(key)
    form = dict((await request.form()).items())
    check_csrf(request, form.get("csrf_token"))
    data, errors = parse_form(resource, form)
    if not errors:
        if resource.on_create:
            resource.on_create(data)
        try:
            crud_for(resource, db, container).create(data)
        except ValidationFailed as exc:
            errors["_form"] = exc.message
    if errors:
        return render(request, "admin/form.html", user, status_code=422, active="admin", resource=resource,
                      entity=None, values=form_values(resource, None, form), errors=errors,
                      options=fk_options(resource, db))
    flash(request, f"{resource.title}: record created.")
    return RedirectResponse(f"/admin/{key}", status_code=303)


@router.get("/{key}/{entity_id}/edit")
def edit_view(key: str, entity_id: int, request: Request, user: User = Depends(require_admin),
              db: Session = Depends(get_db), container: Container = Depends(get_container)):
    resource = get_resource(key)
    entity = crud_for(resource, db, container).get(entity_id)
    return render(request, "admin/form.html", user, active="admin", resource=resource, entity=entity,
                  values=form_values(resource, entity, None), errors={}, options=fk_options(resource, db))


@router.post("/{key}/{entity_id}/edit")
async def update_action(key: str, entity_id: int, request: Request, user: User = Depends(require_admin),
                        db: Session = Depends(get_db), container: Container = Depends(get_container)):
    resource = get_resource(key)
    service = crud_for(resource, db, container)
    entity = service.get(entity_id)
    form = dict((await request.form()).items())
    check_csrf(request, form.get("csrf_token"))
    data, errors = parse_form(resource, form)
    if not errors:
        try:
            service.update(entity_id, data)
        except ValidationFailed as exc:
            errors["_form"] = exc.message
    if errors:
        return render(request, "admin/form.html", user, status_code=422, active="admin", resource=resource,
                      entity=entity, values=form_values(resource, entity, form), errors=errors,
                      options=fk_options(resource, db))
    flash(request, f"{resource.title}: record #{entity_id} saved.")
    return RedirectResponse(f"/admin/{key}", status_code=303)


@router.post("/{key}/{entity_id}/delete")
async def delete_action(key: str, entity_id: int, request: Request, db: Session = Depends(get_db),
                        container: Container = Depends(get_container)):
    resource = get_resource(key)
    form = await request.form()
    check_csrf(request, form.get("csrf_token"))
    crud_for(resource, db, container).delete(entity_id)
    flash(request, f"{resource.title}: record #{entity_id} moved to trash. You can restore it from the trash view.")
    return RedirectResponse(f"/admin/{key}", status_code=303)


@router.post("/{key}/{entity_id}/restore")
async def restore_action(key: str, entity_id: int, request: Request, db: Session = Depends(get_db),
                         container: Container = Depends(get_container)):
    resource = get_resource(key)
    form = await request.form()
    check_csrf(request, form.get("csrf_token"))
    try:
        crud_for(resource, db, container).restore(entity_id)
    except NotFound:
        raise HTTPException(status_code=404, detail="Record not found.")
    flash(request, f"{resource.title}: record #{entity_id} restored.")
    return RedirectResponse(f"/admin/{key}?trash=1", status_code=303)
