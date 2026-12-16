# EventSync - Live Workshop Check-In
## Run in VS Code (Windows)
    py -m venv venv
    venv\Scripts\activate
    pip install -r requirements.txt
    copy .env.example .env
    flask db init
    flask db migrate -m initial
    flask db upgrade
    flask seed
    flask run
Open http://127.0.0.1:5000. Test with `pytest`.

Demo logins (password Ripple@123): ORG-001, VOL-001, STU-001.
Two-browser demo: participant in a private window, volunteer in a normal one.

## Deploy on Vercel
1. Push to GitHub. 2. Create a free Postgres database (e.g. Neon).
3. Import the repo in Vercel. 4. Set SECRET_KEY, DATABASE_URL and a new SEED_PASSWORD. 5. Deploy.
Without DATABASE_URL, data goes to temporary storage and is lost or differs between requests.

## Viva notes
- Why Flask: small, explicit routes and server-side rules.
- Concurrency: unique (user, session) and idempotency key, plus UPDATE ... WHERE taken < capacity in one transaction.
- Who changes records: `roles()` checks on the server; CSRF on every POST.
- Live updates: polling every 2s; a failed poll shows the stale banner.

## Commit messages
design: Ripple theme | core: check-in rules | live: polling dashboard | test: concurrency and rejections

AI assistance was used to build this project (disclose this, as SRS section 12 requires).
