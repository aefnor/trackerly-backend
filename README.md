# Trackerly Backend

FastAPI backend for Trackerly.

## Local Development

Run the API and Postgres with Docker Compose:

```bash
docker compose up --build
```

The API listens on `http://localhost:8000`.

Run the recipe-catalog search tests with the standard library test runner:

```bash
python -m unittest discover -s tests -v
```

Food search uses USDA FoodData Central. Set `USDA_FDC_API_KEY` on the API server for a dedicated quota.
To enable optional meal-photo estimates, nutrition-label reading, and voice transcription, set
`OPENAI_API_KEY` on the API server and restart it. The app sends media only when users choose
to submit a photo or finish a recording for transcription.

## Hosted Deployment

Vercel loads `backend.main:app` from the entrypoint configured in `pyproject.toml`.

For hosted environments, use managed Postgres instead of the local Docker Compose database. The recommended Vercel path is a marketplace Postgres provider such as Neon, then set:

- `DATABASE_URL`: async Postgres URL, preferably `postgresql+asyncpg://...`
- `JWT_SECRET`: production signing secret
- `CORS_ALLOW_ORIGINS`: comma-separated frontend origins, for example `https://trackerly-sand.vercel.app`
- `ENABLE_FOOD_MODEL_DEPLOYMENT=false`: keeps the optional local ML pipeline disabled for serverless deploys

After the backend is deployed, set the frontend Vercel project env var:

```text
EXPO_PUBLIC_API_URL=https://<backend-domain>
```
