import { connection } from "next/server";
import { CaseError, postGuestMessage, readGuest } from "@/lib/cases";

function fail(error: unknown) {
  if (error instanceof CaseError) {
    return Response.json({ error: error.message }, { status: error.status });
  }
  const message = error instanceof Error ? error.message : "Unknown error";
  console.error(message.replace(/postgres:\/\/\S+/gi, "postgres://redacted"));
  return Response.json({ error: "The stay could not be loaded." }, { status: 500 });
}

export async function GET(request: Request) {
  await connection();
  const stay = new URL(request.url).searchParams.get("stay") ?? "lena";
  try {
    return Response.json(await readGuest(stay));
  } catch (error) {
    return fail(error);
  }
}

export async function POST(request: Request) {
  await connection();
  try {
    const body = (await request.json()) as { stay?: unknown; text?: unknown };
    const stay = typeof body.stay === "string" ? body.stay : "";
    const text = typeof body.text === "string" ? body.text : "";
    return Response.json(await postGuestMessage(stay, text));
  } catch (error) {
    return fail(error);
  }
}
