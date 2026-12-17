// The seat picker in the browser.
export interface SeatRequest {
  sailingId: string;
  passenger: string;
}

export async function requestSeat(req: SeatRequest): Promise<number> {
  const res = await fetch("/api/bookings", { method: "POST", body: JSON.stringify(req) });
  return (await res.json()).fare;
}
