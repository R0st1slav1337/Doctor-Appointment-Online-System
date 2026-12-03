# AI usage

We used AI tools as helpers. Every member reads and understands the code before a commit, runs it locally,
and merges only green Pull Requests (SQL tests, Django tests, Angular build in GitHub Actions).
No passwords, keys or real patient data were given to AI tools.

## How we checked AI output (whole team)
- Ran the code locally with the demo database and clicked through the page with every role (guest, patient, doctor, admin, manager).
- Added or ran tests: `database/99_tests.sql`, `python manage.py test api` (401/403 for every endpoint, own data only).
- Compared the result with our rules from Task 7 / [ROLES.md](ROLES.md) and with the database constraints.
- Rewrote or removed what we did not need or did not understand.

## By member

### 24B031854
| Task | AI tool | What AI gave | What I checked or changed |
|---|---|---|---|
| Admin panel, history search, patients tab, doctor schedule, doctor's day view | Claude (claude.ai chat) | Draft code for Django views, SQL functions and Angular pages, delivered as files with "where to paste" notes | Pasted and edited the code myself; kept our existing style and role checks; added the new endpoints to the access test lists; tested every role on the local site; changed rules after my own decisions (e.g. admin reschedules only to the same doctor or the same specialty) |
| Merging teammates' Pull Requests | Claude (claude.ai chat) | Help to resolve merge conflicts and to find broken paths after merges | Checked every conflict by hand, ran all tests before the merge |
| Deploy (Render + Neon) | Claude (claude.ai chat) | Steps for gunicorn, environment variables and the limited DB role on Neon; one commit in the repository was authored by Claude (`d366198`, trial deploy settings) | Created the services myself, kept all passwords only in the Render dashboard, checked `python manage.py check --deploy` and the live site |
| README, docs/ (aim, competitors, SWOT, diagrams), end-term structure | Claude (claude.ai chat) | Drafts of the texts and the use-case / ER / architecture diagrams | Checked the ER diagram against `database/01_schema.sql` and the use cases against ROLES.md; checked competitor facts on their websites; fixed paths after moving the code to `src/` |

### 24B031715
| Task | AI tool | What AI gave | What I checked or changed |
|---|---|---|---|
| Weekly doctor schedules, slot generation, doctor absences | ChatGPT | Draft SQL and backend code | Applied the code locally and checked the database and the application behavior |
| Doctor dashboard, doctor cards and profiles | ChatGPT | Draft Angular and Django code | Integrated the code and checked the website by hand |
| SQL test problems after the doctor list was expanded | ChatGPT | Suggested fixes for the slot-generation tests | Applied the fixes and reviewed the Git changes |
| Multi-language support | ChatGPT | Translation dictionaries, TranslationService, TranslatePipe | Integrated the files, fixed an Angular template syntax error, ran the production build, tested switching between Kazakh, Russian and English |

### 24B032027
| Task | AI tool | What AI gave | What I checked or changed |
|---|---|---|---|
| Django and SQL tests (access rules, passwords, database role) | Claude | Draft tests | Ran the tests locally and checked that CI on GitHub was green before merging |
| Defense notes (what to show on the site and in VS Code) | Claude | A draft demo plan | Tested every demo step myself and changed the notes to match the current site |

### 24B031732
| Task | AI tool | What AI gave | What I checked or changed |
|---|---|---|---|
| Doctor deactivation and automatic rebooking (SQL, Django) | ChatGPT | Draft SQL functions and Django code | Reviewed and integrated the code into the project |
| Notifications and patient approval of a rebooking | ChatGPT | Draft implementation | Checked the implementation and pushed the changes in a Pull Request |
| Database refactoring | ChatGPT | Help to merge SQL files and find duplicate functions | Replaced outdated files and removed unnecessary SQL files myself |
| Tests and debugging | ChatGPT | Help with automated tests and errors | Checked the GitHub CI results before submitting Pull Requests |

### 24B031974
| Task | AI tool | What AI gave | What I checked or changed |
|---|---|---|---|
| Report filters, chart and Excel export | Codex | Draft implementation | Reviewed the changes, checked the API results and the exported Excel file |
| Angular and Django reporting flow | Codex | Explanation of the related files | Reviewed the files and checked how the frontend uses the API |
| Report verification and build checks | Codex | Ran checks of the report API and the build | Reviewed the results (19 report checks passed, test data rolled back) and the Angular build output |
