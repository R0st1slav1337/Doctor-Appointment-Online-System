# Architecture and technologies

![Architecture diagram](architecture.png)

```mermaid
flowchart LR
    U["User's browser<br/>(guest, patient, doctor,<br/>admin, manager)"]
    subgraph Render["Render (free plan)"]
      FE["Frontend<br/>Angular 21, TypeScript<br/>Static Site<br/>src/Frontend"]
      BE["Backend API<br/>Django REST Framework<br/>gunicorn, Web Service<br/>src/Backend"]
    end
    subgraph Neon["Neon (Frankfurt)"]
      DB[("PostgreSQL 17<br/>tables, functions, triggers<br/>database/, seed/")]
    end
    GH["GitHub<br/>repository + Actions CI"]
    U -- "HTTPS: pages (HTML, JS, CSS)" --> FE
    U -- "HTTPS: JSON requests<br/>Authorization: Token" --> BE
    BE -- "SQL over SSL<br/>role clinic_app (least privilege)" --> DB
    GH -- "merge to main = auto deploy" --> Render
```

| Technology | Used for | Why we chose it |
|---|---|---|
| Angular 21 (TypeScript) | Frontend: pages, forms, role-based menu, 3 languages | Learned in our Web Development course; standalone components and lazy loading |
| Django 6 + Django REST Framework | Backend API: login with tokens, roles, booking, admin panel, reports | Python, learned in the course; built-in users, groups and password hashing |
| PostgreSQL 17 | Database: tables, constraints, booking functions, triggers, change history | Rules (no double booking, no overlaps) are checked in the database itself |
| Render + Neon | Hosting of the website, API and database | Free plans, automatic deploy after a merge to `main` |
| GitHub + GitHub Actions | Code, Pull Requests, CI (SQL tests, Django tests, Angular build) | Every member works in a branch, a PR is merged only when the checks are green |
| Argon2 (argon2-cffi) | Password hashes | Slow, memory-hard hashing recommended for passwords |

**How the parts connect.** The browser loads the Angular site. The site sends JSON requests with
`Authorization: Token ...` to the Django API. The API checks the role, then reads and writes the PostgreSQL
database as the limited role `clinic_app` (no DELETE, no DROP/ALTER). The schema is created by the SQL files in
`database/`, demo data comes from `seed/`.
