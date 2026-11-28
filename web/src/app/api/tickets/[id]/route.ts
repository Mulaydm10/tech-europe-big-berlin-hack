import { connection } from "next/server";
import { CaseError, actOnTicket } from "@/lib/cases";

export async function POST(request: Request, context: RouteContext<"/api/tickets/[id]">) {
  await connection();
  try {
    const { id } = await context.params;
    const body = (await request.json()) as Record<string, unknown>;
    const action = typeof body.action === "string" ? body.action : "";
    return Response.json(
      await actOnTicket(id, {
        action,
        staffId: typeof body.staffId === "string" ? body.staffId : undefined,
        note: typeof body.note === "string" ? body.note : undefined,
        shareWithGuests: body.shareWithGuests === true,
        step: typeof body.step === "string" ? body.step : undefined,
        team: typeof body.team === "string" ? body.team : undefined,
        status: typeof body.status === "string" ? body.status : undefined,
        urgency: typeof body.urgency === "string" ? body.urgency : undefined,
        when: typeof body.when === "string" ? body.when : undefined,
        due: typeof body.due === "string" ? body.due : undefined,
        body: typeof body.body === "string" ? body.body : undefined,
        stepId: typeof body.stepId === "string" ? body.stepId : undefined,
        result: typeof body.result === "string" ? body.result : undefined,
        notify: body.notify === true,
      }),
    );
  } catch (error) {
    if (error instanceof CaseError) {
      return Response.json({ error: error.message }, { status: error.status });
    }
    const message = error instanceof Error ? error.message : "Unknown error";
    console.error(message.replace(/postgres:\/\/\S+/gi, "postgres://redacted"));
    return Response.json({ error: "That change did not save." }, { status: 500 });
  }
}
