# BIG PATH BUILDERS

Private Django website for BIG PATH BUILDERS PRIVATE LIMITED. The black, charcoal and gold design uses imagery from the supplied references. The top navigation offers English, Tamil and Sinhala.

## 1. Start locally

Use Python 3.12 or later. Run the commands from the extracted `big-path-builders` directory.

### Windows PowerShell

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:BIGPATH_DEV = "1"
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py createsuperuser
.\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
```

### macOS or Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
export BIGPATH_DEV=1
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver 127.0.0.1:8000
```

Open [http://127.0.0.1:8000/](http://127.0.0.1:8000/) and sign in with the administrator account you just created. The command prompts for your password privately. Use a unique password of at least 15 characters. The archive starts with an empty database created by migrations.

## 2. Configure the portal

1. Open **Administration** in the top navigation. Enter actual values for Labour force, Technician force, Handed-over projects and Projects in progress. Blank counters show a dash. A confirmed zero displays as zero.
2. Create one member account per approved person. Use a lowercase username and a unique temporary password. Send the temporary password directly to that person through your private channel. The person must replace it at first sign-in.
3. Use **Disable access** to revoke a member's access, including existing sessions. **Enable access** restores access for future sign-ins. The site's administrator accounts are created on the server using `createsuperuser`.
4. Find an application under its workforce category. An administrator sees all submitted applications. A member sees their own applications. The category and role keys stay stable across languages.

Regular members can browse all six workforce categories. They can submit the labour application and view their own records. The application includes the reference form's personal details, optional photograph, five main-skill rows, other skills and qualifications, agreement dates and period, experience, licence, notes, declaration, typed signature and signature date.

## 3. Continue development

| File or directory | Purpose |
| --- | --- |
| `bigpath/templates/` | Pages and accessible form markup |
| `bigpath/static/site.css` | Responsive layout and colour palette |
| `bigpath/assets/` | Private reference photographs and the source paper form |
| `bigpath/copy.txt` | English, Tamil and Sinhala interface copy |
| `bigpath/categories.txt` | Six worker categories and 74 roles. Keep existing category and role keys stable when editing labels. |
| `bigpath/company.json` | Company statement from the supplied Word document |
| `bigpath/views.py` and `bigpath/urls.py` | Routes and authorization |
| `bigpath/models.py` and `bigpath/migrations/` | Persistent database models |
| `bigpath/tests.py` | Sign-in, authorization, uploads and localization tests |

Run `python manage.py test` with `BIGPATH_DEV=1` set in the test shell. Run `python manage.py makemigrations` and `python manage.py migrate` when you change the data model.

The four dashboard photos illustrate the coverage areas. The counters are administrator-entered and there are no individual project records in this initial version. Category pages already have a record list for submitted applications. Update the contact section after confirming the locality spelling and inbox. The supplied graphic spells the inbox `bigpath2026@gamail.com`. The site marks the email as pending confirmation. The office number and the separate labour-form number are shown with their respective labels. The sector-wide 2022 estimate in a screenshot is background reference material and is excluded from company counts.

## Hosting the private portal

Local development mode binds to loopback in the example. Leave `BIGPATH_DEV` unset on a hosted server. Set `BIGPATH_SECRET_KEY` to a freshly generated random secret of at least 50 characters and `BIGPATH_HOSTS` to your exact hostname or comma-separated hostnames. Set `BIGPATH_DATA_DIR` to a persistent directory owned by the application account. On Unix restrict the directory to that account. Protect backups too because the database holds applicant details and photographs.

Use a production WSGI server and an HTTPS reverse proxy. For example, on Linux use Gunicorn with `bigpath.wsgi:application` behind a proxy. Run `python manage.py collectstatic` and serve only `static-build/` at `/static/`. Keep `data/` and `bigpath/assets/` out of the proxy's static file roots. Serve the login and the portal from the same HTTPS origin. If the proxy terminates HTTPS, set `BIGPATH_TRUST_HTTPS_PROXY=1` only when the proxy strips incoming `X-Forwarded-Proto` and `X-Real-IP`, sets both headers itself, and is the only permitted route to the app process. Configure the proxy with a 3 MiB request-body limit. Run `python manage.py check --deploy` using production settings, and run `python manage.py clearsessions` periodically. Use the app account's protected directory for backups and test restoration before collecting real applicant records.

The starter uses Django CSRF checks and server-side, expiring sessions, Argon2 password hashing, login attempt limits, and server-side account and record permissions. HTTPS cookies are enabled by the production settings. Two-factor authentication and record retention tools are outside this initial version. Decide who may administer applications and how long to keep applicant records before collecting personal details, photos, or health-related notes.

[Django deployment checklist](https://docs.djangoproject.com/en/5.2/howto/deployment/checklist/)
