import { connection } from "next/server";
import { CaseError, resetSample } from "@/lib/cases";

export async function POST(request: Request) {
  await connection();
  try {
    const body = (await request.json().catch(() => ({}))) as { confirm?: unknown };
    if (body.confirm !== "reset-sample") {
      return Response.json({ error: "Confirmation missing." }, { status: 400 });
    }
    return Response.json(await resetSample());
  } catch (error) {
    if (error instanceof CaseError) {
      return Response.json({ error: error.message }, { status: error.status });
    }
    const message = error instanceof Error ? error.message : "Unknown error";
    console.error(message.replace(/postgres:\/\/\S+/gi, "postgres://redacted"));
    return Response.json({ error: "The sample portfolio could not be reset." }, { status: 500 });
  }
}
