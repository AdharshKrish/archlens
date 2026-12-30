"""Sample FastAPI backend for ArchLens deterministic pipeline tests."""

from fastapi import Depends, FastAPI
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel

app = FastAPI(title="Sample Commerce API")
bearer = HTTPBearer()


class OrderCreate(BaseModel):
    user_id: int
    total_cents: int


def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(bearer)) -> dict[str, str]:
    """Validate JWT bearer token and return user claims."""
    return {"sub": "user-1", "token_present": str(bool(credentials.credentials))}


def publish_event(topic: str, payload: dict[str, object]) -> None:
    """Publish a domain event to the message broker."""
    _ = (topic, payload)


@app.get("/health")
async def health_check() -> dict[str, str]:
    """Public liveness endpoint."""
    return {"status": "ok"}


@app.get("/api/orders")
async def list_orders(user: dict[str, str] = Depends(get_current_user)) -> dict[str, object]:
    """List orders for the authenticated customer."""
    sql = "SELECT id, user_id, total_cents, status FROM orders WHERE user_id = :uid"
    return {"sql": sql, "user": user["sub"], "items": []}


@app.get("/api/orders/{order_id}")
async def get_order(
    order_id: int,
    user: dict[str, str] = Depends(get_current_user),
) -> dict[str, object]:
    """Retrieve a single order along with its owner from users."""
    order_sql = "SELECT id, user_id, total_cents, status FROM orders WHERE id = :oid"
    user_sql = "SELECT id, email, full_name FROM users WHERE id = :uid"
    return {"order_id": order_id, "order_sql": order_sql, "user_sql": user_sql, "viewer": user["sub"]}


@app.post("/api/orders")
async def create_order(
    body: OrderCreate,
    user: dict[str, str] = Depends(get_current_user),
) -> dict[str, object]:
    """Persist a new order and emit order.created."""
    insert_sql = "INSERT INTO orders (user_id, total_cents, status) VALUES (:uid, :total, 'pending')"
    publish_event("order.created", {"user_id": body.user_id, "total_cents": body.total_cents})
    return {"sql": insert_sql, "created_by": user["sub"], "status": "pending"}


@app.get("/api/users/{user_id}")
async def get_user_profile(user_id: int) -> dict[str, object]:
    """Public profile lookup intentionally omitted from openapi.yaml."""
    sql = "SELECT id, full_name, role FROM users WHERE id = :uid"
    return {"user_id": user_id, "sql": sql}
