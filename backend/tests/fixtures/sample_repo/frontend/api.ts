export interface OrderPayload {
  user_id: number;
  total_cents: number;
}

export async function fetchOrders(token: string) {
  const resp = await fetch("/api/orders", {
    headers: { Authorization: `Bearer ${token}` },
  });
  return resp.json();
}

export async function fetchOrderById(orderId: number, token: string) {
  const resp = await fetch(`/api/orders/${orderId}`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  return resp.json();
}

export async function createOrder(payload: OrderPayload, token: string) {
  const resp = await fetch("/api/orders", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
    },
    body: JSON.stringify(payload),
  });
  return resp.json();
}

export async function fetchUserProfile(userId: number) {
  const resp = await fetch(`/api/users/${userId}`);
  return resp.json();
}
