# STOCKER

STOCKER is a Flask educational paper-trading application. Orders use simulated cash and are never sent to a brokerage. The existing account, portfolio, watchlist, chart, trade, transaction, and profile features remain available.

## Features

- Customer registration, email/password login, password reset, hashed passwords, CSRF protection, session cookies, and hashed login-attempt audit records with per-account/IP throttling.
- Market dashboard, stock search, line/candlestick charts, 1D/1W/1M/1Y history selection, watchlist, paper trading, portfolio, and transaction history.
- Optional Finnhub quotes and candles. Provider data may be delayed; when unavailable, the UI labels prices and chart series as illustrative demo data. Quotes refresh every 60 seconds on the Markets page.
- Transparent rules-based technical analysis (RSI, moving averages, MACD, volatility, and available volume), risk notes, and a constrained market assistant. It does not claim to be a trained AI model; it does not invent fundamentals or news. It withholds directional recommendations unless both the quote and adequate price history are provider-sourced.
- Optional device passkeys using WebAuthn user verification (for example Windows Hello or Face ID). Biometric checks happen on the device; STOCKER stores a public key, not face images or biometric templates. Device verification may use a PIN or another approved authenticator method.
- Separate administrator login/dashboard, customer activation controls, system configuration status, recent analysis records, and audit activity.
- SQLite by default; PostgreSQL and MySQL URLs are supported. S3 profile image uploads and SES reset email use the AWS SDK credential provider chain (prefer IAM roles).

## Run locally

Requires Python 3.10 or later.

```powershell
cd stocker
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Set strong, unique secrets in `.env` before use beyond local evaluation:

```text
SECRET_KEY=<random secret>
RESET_TOKEN_SECRET=<different random secret>
ADMIN_EMAIL=<administrator email>
ADMIN_PASSWORD=<strong administrator password>
```

Then start the server:

```powershell
python run.py
```

Open <http://127.0.0.1:5000>. On first run, STOCKER creates its SQLite database and a demo customer:

- Email: `demo@stocker.example.com`
- Password: `Demo123!`

The demo account has simulated holdings. New registrations begin with $100,000 in simulated cash. Never expose the demo account on a public deployment.

### Real market data

Request a Finnhub API token and set `MARKET_DATA_API_KEY` in `.env`. Provider access, symbol coverage, market hours, and latency are subject to the provider and plan. STOCKER does not represent Finnhub data as exchange-direct real-time data. Without a usable token, illustrative values are shown and the technical analyzer explicitly withholds BUY/SELL/HOLD.

### Device passkeys

Passkeys require a secure context: browsers allow `localhost` for local development; deployed sites must use HTTPS. Configure `WEBAUTHN_RP_ID` to the site's host name and `WEBAUTHN_ORIGIN` to its exact HTTPS origin. Sign in with email/password, open Profile, affirm consent, and register the device. Email/password remains available as an alternative. Removing passkeys from Profile deletes their server-side credential records.

## Configuration

`DATABASE_URL` accepts SQLAlchemy URLs:

```text
sqlite:///stocker.db
postgresql+psycopg://user:password@host:5432/stocker
mysql+pymysql://user:password@host:3306/stocker
```

Other environment settings are documented in `.env.example`. `ADMIN_EMAIL` and `ADMIN_PASSWORD` create the initial administrator only when that email is not already registered; changing the environment password does not overwrite an existing admin password. Set `SESSION_COOKIE_SECURE=true` behind HTTPS. Do not commit `.env`.

The application currently calls `db.create_all()` and applies a small additive compatibility change for the account-active flag. This is appropriate for the included demo; use a migration framework and reviewed migrations for production schema changes.

## AWS deployment outline

This repository contains AWS-compatible configuration and SDK integration points; it does not automatically provision cloud infrastructure.

1. Deploy the application on EC2 in a private application subnet where practical, behind an HTTPS load balancer or reverse proxy. Use Gunicorn rather than Flask's development server.
2. Provision RDS PostgreSQL or MySQL in private subnets and restrict database ingress to the application security group. Supply `DATABASE_URL` through Secrets Manager or the deployment environment.
3. Assign an EC2 IAM role with least-privilege access; do not put AWS access keys in application code. Grant only the S3 actions and object prefix needed for profile images, and SES send permission only if reset emails are enabled.
4. Store `SECRET_KEY`, `RESET_TOKEN_SECRET`, `ADMIN_PASSWORD`, and any market API token in AWS Secrets Manager. Inject them at runtime and rotate them under an operational plan.
5. Set `SESSION_COOKIE_SECURE=true`, `WEBAUTHN_RP_ID` to the public hostname, and `WEBAUTHN_ORIGIN` to its HTTPS origin. Use TLS between components where appropriate.
6. Configure CloudWatch agent or managed log shipping and alarms for application errors, instance health, and RDS availability. Avoid logging credentials, reset tokens, or biometric data.
7. Back up RDS, apply reviewed database migrations, configure health checks, and test restore and secret-rotation procedures before production use.

Example Gunicorn command:

```powershell
.\.venv\Scripts\gunicorn.exe --workers 2 --bind 127.0.0.1:8000 run:app
```

## Tests

```powershell
python -m unittest discover -s tests
```

## Scope and limitations

- The included stock catalog is curated and small; it is not a full exchange listing.
- The analyzer is deterministic technical analysis, not a generative AI model or personalized financial adviser. It does not currently ingest news, sentiment, or company financial statements.
- Passkey authentication delegates local user verification to the operating system/authenticator. It cannot guarantee that the authenticator uses facial recognition specifically.
- Administrator account management is limited to listing customers and enabling/disabling customer accounts. Initial admin recovery and password resets are managed operationally by the deployment owner.
- CloudWatch, RDS, EC2, and Secrets Manager resources require separate AWS infrastructure provisioning; deployment settings alone do not create or validate them.
- This project is educational and is not investment advice. It does not place real brokerage trades or promise returns.
