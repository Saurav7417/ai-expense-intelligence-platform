# API reference

Generated from the running app by `backend/scripts/export_openapi.py`. Interactive docs: `/docs` (Swagger UI) and `/redoc` when the API is running. All routes except register, login, `/api/meta` and `/health` need `Authorization: Bearer <token>`.

| Method | Path | Summary / function | Auth |
|---|---|---|---|
| POST | `/api/auth/register` | Register | no |
| POST | `/api/auth/login` | Login | no |
| GET | `/api/auth/me` | Me | yes |
| GET | `/api/meta` | Meta | no |
| GET | `/api/dashboard` | Dashboard | yes |
| GET | `/api/expenses` | List Expenses | yes |
| POST | `/api/expenses` | Create Expense | yes |
| POST | `/api/expenses/suggest-category` | Suggest Category | yes |
| GET | `/api/expenses/{expense_id}` | Get Expense | yes |
| PATCH | `/api/expenses/{expense_id}` | Update Expense | yes |
| DELETE | `/api/expenses/{expense_id}` | Delete Expense | yes |
| POST | `/api/expenses/{expense_id}/confirm-category` | Confirm Category | yes |
| GET | `/api/budgets` | List Budgets | yes |
| PUT | `/api/budgets/{category_id}` | Set Budget | yes |
| DELETE | `/api/budgets/{category_id}` | Delete Budget | yes |
| POST | `/api/imports/preview` | Preview | yes |
| POST | `/api/imports/commit` | Commit | yes |
| POST | `/api/insights/ask` | Ask | yes |
| GET | `/api/insights/monthly-summary` | Monthly Summary | yes |
| GET | `/health` | Health | no |
