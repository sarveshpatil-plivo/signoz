# AGENTS.md — Plivo SMS alert notifier

Integration-specific context for the Plivo alert channel in SigNoz. Read this before changing the notifier or its config plumbing.

## What this is

A native SigNoz alert-notifier channel that sends alert notifications as SMS through the Plivo Messages API. It fires when an alert routed to a Plivo-configured receiver transitions state, mirroring the slack/msteamsv2 notifiers.

## Plivo contract (ground truth: Plivo KB `sms.md`)

- Auth: HTTP Basic, `Auth ID` : `Auth Token`. Set on the request header, never in the URL.
- Endpoint: `POST https://api.plivo.com/v1/Account/{AUTH_ID}/Message/`.
- Request body: `{"src": "<sender>", "dst": "<E.164>", "text": "<body>", "type": "sms"}`.
- Multiple recipients: joined with `<` (not comma/array), e.g. `+14150000001<+14150000002`.
- Success response: HTTP 202 Accepted (`message(s) queued`). Queued != delivered; delivery status arrives on a separate webhook, which this alert channel does not wire.
- `src` must be a Plivo number, short code, or (country-permitting) alphanumeric sender ID.

## Files

- `pkg/types/alertmanagertypes/plivo.go` — `PlivoReceiverConfig` (config type + defaults + `UnmarshalYAML`). Mirrors `googlechat.go`.
- `pkg/alertmanager/alertmanagernotify/plivo/plivo.go` — the notifier (`New`, `Notify`).
- Wiring touched (the native-notifier path GoogleChat scaffolded but never completed):
  - `pkg/types/alertmanagertypes/receiver.go` — `PlivoConfigs` field + defaulting loop in `NewReceiver`.
  - `pkg/types/alertmanagertypes/config.go` — `customReceiverConfigs.Plivo`, `isEmpty`, `customConfigsOf`, `newRawFromConfig`, `GetReceiver`, `applyNativeDefaults`.
  - `pkg/alertmanager/alertmanagernotify/receiver.go` — `plivo.Integration` in `customNotifierIntegrations` + the `nc.PlivoConfigs` loop in `NewReceiverIntegrations`.

The channel-type discriminator (`plivo`) is derived automatically by reflection in `channel.go` from the `plivo_configs` yaml tag, and the JSONSchema oneOf branch is auto-collected — no enum to extend.

## Config example (receiver JSON)

```json
{
  "name": "oncall-sms",
  "plivo_configs": [
    {
      "auth_id": "MAXXXXXXXXXXXXXXXXXX",
      "auth_token": "your-plivo-auth-token",
      "src": "+14150000002",
      "dst": ["+14150000001"],
      "send_resolved": true
    }
  ]
}
```

`title` and `text` are Go alert templates with sensible defaults; `http_config` defaults from the global config. `auth_token` is a `config.Secret` and is persisted (SigNoz sets `MarshalSecretValue = true`).

## Scope notes

- SMS only. Plivo Voice (a phone call that reads out the alert, 201 on `POST Call/`) is NOT built: SigNoz alerting has no voice-call notifier concept — every channel is a text/payload push, so there is no slot to mirror. Voice would be a speculative new channel shape.
- Get Plivo credentials: https://cx.plivo.com/?utm_source=github&utm_medium=oss&utm_campaign=signoz (console is `cx.plivo.com`, not `console.plivo.com`).

## Testing

`alertmanagertypes.TestReceiver` exercises the notifier end to end via `CreateReceiver` -> `NewReceiverIntegrations`, which is why `http_config` must be defaulted before `New` dereferences `*c.HTTPConfig`. A `plivo_test.go` mirroring `slack_test.go` (stub `postFunc`, assert body/basic-auth/202) is the natural next step.
