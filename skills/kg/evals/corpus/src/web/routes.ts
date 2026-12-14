export function listOrders(req) {
  return db.orders(req.user)
}

export const cancelOrder = async (req) => {
  return db.cancel(req.params.id)
}
