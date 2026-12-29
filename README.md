# FITTAU - studio management system (Part B)

Flask web application on top of the MySQL database designed in Part A.

## Run
1. Create the database: run `sql/table_creation.sql`, then `sql/data_insert.sql` (MySQL 8.0.16+).
2. `pip install -r requirements.txt`
3. Set the connection (environment variables): `DB_HOST`, `DB_USER`, `DB_PASSWORD`, `DB_NAME` (default `fittau`), `SECRET_KEY`.
4. `python app.py`  (on a PaaS use `wsgi.py`).

Test accounts (from `sql/data_insert.sql`; every password is the user's first name + `1234!`): manager `eran.tascesme@fittau.example` / `Eran1234!`, second manager `eili.regonis@fittau.example` / `Eili1234!`, trainees `member1@fittau.example` / `Inbar1234!` and `member2@fittau.example` / `Roni1234!`. Passwords are stored as plain text (the assignment does not ask for encryption).

## Structure
| File | Role |
|---|---|
| `config.py`, `clock.py` | settings and business constants, the studio clock (Israel time) |
| `db.py` | MySQL connection per request, cursor and `transaction()` helpers |
| `app.py` | all the pages (routes): login/registration, `/trainee/...`, `/manager/...` - in one file, as in the course exercises |
| `users.py` | finding a user by email, registering a new trainee |
| `subscriptions.py`, `trainings.py`, `staff.py` | business rules (validated in code, nothing is saved when a rule is broken) |
| `reports.py` | the management reports (Part A queries) |
| `templates/`, `static/` | Jinja2 pages, CSS, logo |
| `tests/` | pytest suite (runs on a SQLite copy of the schema + seed, no MySQL needed) |
| `sql/query.sql` | the five Part A report queries (the site runs the same queries with a parameter for "now" instead of `NOW()`) |
| `tools/generate_fittau_seed.py` | regenerates `sql/data_insert.sql` (pass the reference date as argument) |

## Assumptions
- Training duration is 60 minutes for every training (the schema stores only the start time).
- Studio time is Asia/Jerusalem; "held" means the start time has passed.
- Payments are simulated (no card data). A subscription period is `[start, start + months)`.
- A trainee who is not yet approved can log in and sign the health declaration, but cannot buy a subscription.
- Active trainer = never removed; removal date is today. A removed trainer keeps his past and already-assigned trainings.
- The extra payment of a special registration is assigned to the month of the training in the revenue report.
- A type's maximum cannot be set below the registrations of a future training of that type.
- The site language is English.
