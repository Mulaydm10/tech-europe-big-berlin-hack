# Guest widget backend API

The frontend can use these endpoints to report a guest issue and display the
Concierge's replies. This branch adds backend code only.

## Configuration

- `FIXFLOW_WIDGET_SECRET`: at least 32 characters; signs reservation-scoped guest tokens.
- `FIXFLOW_WIDGET_ISSUER_KEY`: secret used by the trusted host server to request a guest token.
- `FIXFLOW_WIDGET_ORIGINS`: optional comma-separated list of trusted frontend origins for CORS, for example `https://stays.example.com,http://localhost:5173`. Same-origin requests work without it.
- `GEMINI_API_KEY`: enables the live AI Concierge. Without it, the existing rule-based fallback responds.

Keep both widget secrets on the server. Never expose the issuer key in browser code.
The host server should verify the user's booking before requesting a token.

## Issue a guest token (server to server)

`POST /api/widget/tokens` with header `X-FixFlow-Issuer-Key` and JSON:

```json
{"reservation_id":"R-5001"}
```

Response:

```json
{"reservation_id":"R-5001","token":"<signed-token>","expires_at":1790000000}
```

Tokens are valid for 24 hours and only for the specified reservation. The
frontend receives the guest token from its own trusted host server.

## Read the conversation

`GET /api/widget/R-5001` with `Authorization: Bearer <signed-token>` returns:

```json
{
  "version": 3,
  "reservation": {"id": "R-5001", "unit_name": "Loft 1.01"},
  "messages": [
    {"at": "2026-11-28T15:00:00", "from": "host", "text": "How can I help?"}
  ]
}
```

For polling, send `?v=<last-version>`. If nothing changed, the response is
`{"unchanged":true,"version":3}`.

## Report an issue or continue the conversation

`POST /api/widget/R-5001/messages` with the same Authorization header and JSON:

```json
{"text":"The Wi-Fi is not working"}
```

The response contains `version`, `reservation`, the full `messages` history,
and `replies` from this turn. The existing Concierge handles the message first;
it creates or escalates a case through the existing engine when appropriate.

The widget API returns only the authenticated reservation's conversation. The
older demo endpoints (`/api/state`, `/api/message`) remain unauthenticated, so
the application as a whole still needs access control before public deployment.
