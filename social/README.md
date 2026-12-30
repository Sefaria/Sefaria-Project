# social/ — what Sefaria serves for Sefaria Social

Sefaria Social (rooms, posts, shiurim; its own repository and server) relies on Sefaria for who
people are and for a few things only Sefaria can do. Everything Sefaria does for Social lives in
this app, and every route it serves follows one of three shapes:

| Shape                                   | Who calls it            | How it is authenticated                                                         |
| --------------------------------------- | ----------------------- | ------------------------------------------------------------------------------- |
| `/api/social/<name>`                    | the reader in a browser | the signed-in session (CSRF applies)                                            |
| `/api/social/internal/<name>`           | Social's server only    | `X-Sefaria-Signature`, HMAC-SHA256 with `SOCIAL_INTERNAL_SECRET` (`signing.py`) |
| `/.well-known/sefaria-social-jwks.json` | anyone                  | public (key discovery at the standard location)                                 |

Sefaria also calls Social: the `user.deleted` webhook goes to Social's `/api/v1/internal/user-deleted`,
signed the same way with `USER_DELETED_WEBHOOK_SECRET`.

## Endpoints and modules

| Route                                       | Module                        | What it does                                                                                                        |
| ------------------------------------------- | ----------------------------- | ------------------------------------------------------------------------------------------------------------------- |
| `POST /api/social/token`                    | `token.py`, `views.py`        | a short-lived RS256 identity token for the signed-in user                                                           |
| `GET /.well-known/sefaria-social-jwks.json` | `token.py`, `views.py`        | the public keys that verify those tokens                                                                            |
| `POST /api/social/internal/room-invites`    | `room_invites.py`, `tasks.py` | an emailed room invitation: an active account's id, or one email sent through the site's backend (anymail/Mandrill) |
| (outbound) `user.deleted` webhook           | `user_deleted.py`, `tasks.py` | tells Social an account was deleted                                                                                 |

Celery tasks are named `social.*`. Settings: `SOCIAL_TOKEN_PRIVATE_KEYS`, `SOCIAL_TOKEN_ISSUER`,
`SOCIAL_TOKEN_LIFETIME_SECONDS`, `SOCIAL_INTERNAL_SECRET`, `USER_DELETED_WEBHOOK_URLS`,
`USER_DELETED_WEBHOOK_SECRET` (defaults, all off, in `sefaria/settings.py`; meanings in
`sefaria/local_settings_example.py`). Email templates: `templates/email/social_room_invitation_*`.

## Adding something for Social

Put the code here, route it in `urls.py` under one of the shapes above, sign server-to-server
calls with `signing.py`, name Celery tasks `social.<name>`, and add tests in `social/tests/`.
