import { connection } from "next/server";
import { CaseError, readDesk } from "@/lib/cases";

export async function GET() {
  await connection();
  try {
    return Response.json(await readDesk());
  } catch (error) {
    if (error instanceof CaseError) {
      return Response.json({ error: error.message }, { status: error.status });
    }
    const message = error instanceof Error ? error.message : "Unknown error";
    console.error(message.replace(/postgres:\/\/\S+/gi, "postgres://redacted"));
    return Response.json({ error: "The desk could not be loaded." }, { status: 500 });
  }
}
