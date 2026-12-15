import asyncio
import logging
import math
from secrets import token_hex
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from backend import schema
from backend.recipe_catalog import get_recipe as get_catalog_recipe
from backend.recipe_catalog import search_recipes as search_catalog_recipes
from fastapi import FastAPI, HTTPException, Depends, Query, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
import jwt
from sqlalchemy import func, inspect, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio.session import (
    AsyncSession,
    async_sessionmaker,
)
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.sql import select
from sqlalchemy import delete
from backend.models import (
    Base, DiaryActivity, FastSession, FoodEntry, GroceryCheck, HealthDailySummary,
    HealthSyncConnection, HealthWorkout, NutritionEstimateComparison, NutritionGoal, PlannedMeal, SavedMeal, SavedPlanTemplate,
    User, WeightLog,
)
import datetime
from backend.food import analyze_food_sentence_locally
from backend.catalog import estimate_catalog_nutrition, search_usda
from backend.photo import PhotoEstimate, PhotoRequest, estimate_photo, photo_estimates_enabled
from backend.voice import VoiceRequest, transcribe_meal
from backend.passwords import hash_password, verify_password
from typing import AsyncGenerator
from fastapi.middleware.cors import CORSMiddleware


# Use the DATABASE_URL from the environment (injected via Docker Compose)
import os

HAS_CONFIGURED_DATABASE = bool(os.getenv("DATABASE_URL") or os.getenv("POSTGRES_URL"))


def _get_database_config() -> tuple[str, dict[str, bool]]:
    database_url = os.getenv("DATABASE_URL") or os.getenv("POSTGRES_URL")
    if not database_url:
        return (
            "postgresql+asyncpg://fooduser:foodpass@localhost:5432/foodtracker",
            {},
        )

    connect_args = {}

    if database_url.startswith("postgres://"):
        database_url = database_url.replace("postgres://", "postgresql://", 1)

    if database_url.startswith("postgresql://"):
        database_url = database_url.replace("postgresql://", "postgresql+asyncpg://", 1)

    parts = urlsplit(database_url)
    if parts.query:
        query = dict(parse_qsl(parts.query, keep_blank_values=True))
        query.pop("channel_binding", None)
        sslmode = query.pop("sslmode", None)
        if sslmode and sslmode != "disable":
            connect_args["ssl"] = True
        database_url = urlunsplit(
            (parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment)
        )

    return database_url, connect_args


DATABASE_URL, DB_CONNECT_ARGS = _get_database_config()
JWT_SECRET = os.getenv("JWT_SECRET") or token_hex(32)

# SQLAlchemy Setup
engine = create_async_engine(
    DATABASE_URL,
    connect_args=DB_CONNECT_ARGS,
    echo=os.getenv("SQLALCHEMY_ECHO") == "true",
)
SessionLocal = async_sessionmaker(bind=engine, expire_on_commit=False)

# FastAPI App
app = FastAPI()
logger = logging.getLogger(__name__)
logging.getLogger("httpx").setLevel(logging.WARNING)


@app.exception_handler(RequestValidationError)
async def log_validation_error(request: Request, exc: RequestValidationError):
    # Keep diagnostics useful without putting submitted health data in logs.
    issues = [
        {"location": error.get("loc", ()), "message": error.get("msg", "Invalid value")}
        for error in exc.errors()
    ]
    logger.warning("Request validation failed: path=%s issues=%s", request.url.path, issues)
    return JSONResponse(status_code=422, content={"detail": jsonable_encoder(exc.errors())})

# cors
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        origin.strip()
        for origin in os.getenv("CORS_ALLOW_ORIGINS", "*").split(",")
        if origin.strip()
    ],
    # Vercel assigns each frontend deployment a distinct trackerly-<hash>
    # hostname. Allow those project preview URLs as well as the stable alias
    # listed in CORS_ALLOW_ORIGINS so browser sign-up works from previews.
    allow_origin_regex=r"^https://trackerly(?:-[a-z0-9-]+)?\.vercel\.app$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
async def startup():
    if os.getenv("VERCEL") and not HAS_CONFIGURED_DATABASE:
        print("Skipping database startup: DATABASE_URL/POSTGRES_URL is not configured")
        return

    async with engine.begin() as conn:
        # Serialize schema setup across the desktop and LAN server processes.
        await conn.execute(text("SELECT pg_advisory_xact_lock(34122807)"))
        await conn.run_sync(Base.metadata.create_all)
        columns = await conn.run_sync(
            lambda connection: inspect(connection).get_columns("foodentry")
        )
        if not any(column["name"] == "user_id" for column in columns):
            # Historical rows have no trustworthy owner. Preserve them without
            # exposing them through any account's diary.
            await conn.execute(text(
                'ALTER TABLE foodentry ADD COLUMN user_id INTEGER REFERENCES "user" (id)'
            ))
            await conn.execute(text(
                "CREATE INDEX ix_foodentry_user_date ON foodentry (user_id, date, id)"
            ))
        if not any(column["name"] == "meal" for column in columns):
            await conn.execute(text("ALTER TABLE foodentry ADD COLUMN meal VARCHAR(12)"))
        if not any(column["name"] == "favorite" for column in columns):
            await conn.execute(text("ALTER TABLE foodentry ADD COLUMN favorite BOOLEAN NOT NULL DEFAULT FALSE"))
        for table, column, definition in (
            ("savedmeal", "servings", "INTEGER NOT NULL DEFAULT 1"),
            ("savedmeal", "instructions", "VARCHAR(4000)"),
            ("plannedmeal", "servings", "DOUBLE PRECISION NOT NULL DEFAULT 1"),
        ):
            existing = await conn.run_sync(
                lambda connection: inspect(connection).get_columns(table)
            )
            if not any(item["name"] == column for item in existing):
                await conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {definition}"))


@app.get("/health")
async def health():
    return {"status": "ok"}


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    if os.getenv("VERCEL") and not HAS_CONFIGURED_DATABASE:
        raise HTTPException(
            status_code=503,
            detail="Database is not configured for this deployment.",
        )

    async with SessionLocal() as session:
        yield session


bearer_auth = HTTPBearer(auto_error=False)


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_auth),
    db: AsyncSession = Depends(get_db),
) -> User:
    unauthorized = HTTPException(
        status_code=401,
        detail="Sign in to access your diary.",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if credentials is None:
        raise unauthorized

    try:
        claims = jwt.decode(
            credentials.credentials,
            JWT_SECRET,
            algorithms=["HS256"],
            options={"require": ["sub", "exp"]},
        )
        user_id = int(claims["sub"])
    except (jwt.InvalidTokenError, ValueError):
        raise unauthorized from None

    user = await db.get(User, user_id)
    if user is None:
        raise unauthorized
    return user


# signin
@app.post("/signin/")
async def signin(user: schema.UserSignIn, db: AsyncSession = Depends(get_db)):
    email = user.email.strip()
    db_user = await db.scalar(
        select(User).where(func.lower(User.email) == email.lower())
        .order_by((User.email == email).desc(), User.id).limit(1)
    )
    if not db_user or not await asyncio.to_thread(verify_password, user.password, db_user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid username or password")
    if not db_user.password_hash.startswith("scrypt:"):
        db_user.password_hash = await asyncio.to_thread(hash_password, user.password)
        await db.commit()

    token = jwt.encode(
        {
            "sub": str(db_user.id),
            "exp": datetime.datetime.now(datetime.timezone.utc)
            + datetime.timedelta(hours=24),
        },
        JWT_SECRET,
        algorithm="HS256",
    )

    return {"token": token}


@app.post("/signup/", response_model=schema.UserRead)
async def signup(user: schema.User, db: AsyncSession = Depends(get_db)):
    user_data = user.model_dump(exclude={"password", "password_hash"})
    user_data = {field: value.strip() for field, value in user_data.items()}
    email = user_data["email"].lower()
    if not all(user_data.values()) or "@" not in email:
        raise HTTPException(status_code=422, detail="Enter a valid email and complete your profile.")
    await db.execute(text("SELECT pg_advisory_xact_lock(34122808, hashtext(:email))"), {"email": email})
    if await db.scalar(select(User.id).where(func.lower(User.email) == email).limit(1)):
        raise HTTPException(status_code=409, detail="An account already uses this email.")
    user_data["email"] = email
    user_data["password_hash"] = await asyncio.to_thread(hash_password, user.password)
    user_db = User(**user_data)
    db.add(user_db)
    await db.commit()
    await db.refresh(user_db)
    return user_db


@app.post("/forgot-password/")
async def forgot_password(user: schema.UserForgotPassword):
    raise HTTPException(status_code=501, detail="Password reset is unavailable.")


@app.get("/session/", response_model=schema.UserRead)
async def read_session(user: User = Depends(get_current_user)):
    return user


@app.patch("/profile/", response_model=schema.UserRead)
async def update_profile(
    profile: schema.ProfileUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    values = {key: value.strip() for key, value in profile.model_dump().items()}
    if not all(values.values()):
        raise HTTPException(status_code=422, detail="Enter a username and both names.")
    for key, value in values.items():
        setattr(user, key, value)
    user.updated_time = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
    await db.commit()
    return user


@app.get("/foods/search")
async def search_foods(
    q: str = Query(min_length=2, max_length=120),
    user: User = Depends(get_current_user),
):
    query = q.strip()
    if len(query) < 2:
        raise HTTPException(status_code=422, detail="Enter at least two search characters.")
    return await search_usda(query)


@app.get("/photo-estimates/status")
def photo_status(user: User = Depends(get_current_user)):
    return {"enabled": photo_estimates_enabled(), "voice_enabled": photo_estimates_enabled()}


@app.post("/photo-estimates/", response_model=PhotoEstimate)
def photo_estimate(request: PhotoRequest, user: User = Depends(get_current_user)):
    return estimate_photo(request)


@app.post("/voice-transcriptions/")
def voice_transcription(request: VoiceRequest, user: User = Depends(get_current_user)):
    return {"text": transcribe_meal(request)}


def _apply_model_nutrition(parsed: dict, estimate: dict[str, float]) -> None:
    for key, target in (("fiber_g", "fiber_content"),):
        if key in estimate:
            parsed[target] = f"{estimate[key]:.1f} g"
    if "sugar_g" in estimate:
        parsed["sugar"] = {"total": f"{estimate['sugar_g']:.1f} g"}
    if "sodium_mg" in estimate:
        parsed["sodium"] = f"{estimate['sodium_mg']:.0f} mg"
    if "cholesterol_mg" in estimate:
        parsed["cholesterol"] = f"{estimate['cholesterol_mg']:.0f} mg"
    fats = parsed.get("fats") or {}
    if "fats" in estimate:
        fats["total"] = estimate["fats"]
    if "saturated_fat_g" in estimate:
        fats["saturated_fats"] = f"{estimate['saturated_fat_g']:.1f} g"
    if "trans_fat_g" in estimate:
        fats["trans_fats"] = f"{estimate['trans_fat_g']:.1f} g"
    parsed["fats"] = fats
    micro_keys = ("calcium_mg", "iron_mg", "potassium_mg", "vitamin_c_mg")
    micronutrients = parsed.get("micronutrients") or {}
    micronutrients.update({key: estimate[key] for key in micro_keys if key in estimate})
    parsed["micronutrients"] = micronutrients


@app.post("/analyze-food-sentence/")
async def analyze_food_sentence(
    request: schema.TextRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    parsed = analyze_food_sentence_locally(request.sentence)
    portion = parsed.get("portion_size") or {}
    nutrition = await estimate_catalog_nutrition(
        parsed.get("food_name") or request.sentence,
        str(portion.get("amount") or "1"),
        str(portion.get("unit") or "serving"),
    )
    if nutrition:
        estimate_source = "Apple on-device estimate" if request.nutrition_estimate else "Backend heuristic estimate"
        estimate_values = request.nutrition_estimate or {
            "calories": parsed.get("calories_per_portion"),
            "carbohydrates": (parsed.get("macronutrients") or {}).get("carbohydrates"),
            "proteins": (parsed.get("macronutrients") or {}).get("proteins"),
            "fats": (parsed.get("macronutrients") or {}).get("fats"),
        }
        usda_values = {
            "calories": nutrition.get("calories_per_portion"),
            **(nutrition.get("macronutrients") or {}),
            "micronutrient_details": nutrition.get("micronutrients") or {},
            "fiber_content": nutrition.get("fiber_content"),
            "sugar": nutrition.get("sugar") or {},
            "sodium": nutrition.get("sodium"),
            "cholesterol": nutrition.get("cholesterol"),
            "fat_details": nutrition.get("fats") or {},
        }
        comparisons = []
        for key in ("calories", "carbohydrates", "proteins", "fats"):
            guessed = estimate_values.get(key)
            catalog_value = usda_values.get(key)
            if guessed is None or catalog_value is None:
                continue
            try:
                guessed_number = float(guessed)
                catalog_number = float(catalog_value)
            except (TypeError, ValueError):
                continue
            if not (math.isfinite(guessed_number) and math.isfinite(catalog_number)):
                continue
            denominator = max(abs(guessed_number), abs(catalog_number), 1.0)
            comparisons.append(max(0.0, 1 - abs(guessed_number - catalog_number) / denominator) * 100)
        match_percent = round(sum(comparisons) / len(comparisons), 1) if comparisons else 0.0
        use_usda = match_percent < 50
        if use_usda:
            parsed.update(nutrition)
            selected_source = nutrition["nutrition_source"]
            parsed["estimated"] = bool(nutrition["nutrition_is_estimated"])
            decision = f"USDA values selected because the estimate matched by {match_percent:g}% (below 50%)."
        else:
            parsed.update(nutrition)
            parsed["calories_per_portion"] = estimate_values.get("calories")
            parsed["macronutrients"] = {
                **(parsed.get("macronutrients") or {}),
                "carbohydrates": estimate_values.get("carbohydrates"),
                "proteins": estimate_values.get("proteins"),
                "fats": estimate_values.get("fats"),
            }
            if request.nutrition_estimate:
                _apply_model_nutrition(parsed, request.nutrition_estimate)
            selected_source = estimate_source
            parsed["nutrition_source"] = selected_source
            parsed["nutrition_match"] = nutrition["nutrition_match"]
            parsed["nutrition_match_percent"] = match_percent
            parsed["nutrition_estimate_values"] = estimate_values
            parsed["nutrition_usda_values"] = usda_values
            parsed["estimated"] = True
            decision = f"{estimate_source} retained; it matched USDA by {match_percent:g}%."
        parsed["nutrition_match_percent"] = match_percent
        parsed["nutrition_selected_source"] = selected_source
        parsed["nutrition_estimate_values"] = estimate_values
        parsed["nutrition_usda_values"] = usda_values
        parsed["nutrition_decision"] = decision
        parsed["user_notes"] = (
            f"{decision} Catalog match: {nutrition['nutrition_match']} ({nutrition['nutrition_source']}). "
            f"Portion basis: approximately {nutrition['estimated_grams']:g} g."
        )

        db.add(NutritionEstimateComparison(
            user_id=user.id,
            food_name=str(parsed.get("food_name") or request.sentence)[:300],
            match_percent=match_percent,
            selected_source=selected_source[:80],
            estimate_values=estimate_values,
            usda_values=usda_values,
            selected_values={
                "calories": parsed.get("calories_per_portion"),
                **(parsed.get("macronutrients") or {}),
                "micronutrient_details": parsed.get("micronutrients") or {},
                "fiber_content": parsed.get("fiber_content"),
                "sugar": parsed.get("sugar") or {},
                "sodium": parsed.get("sodium"),
                "cholesterol": parsed.get("cholesterol"),
                "fat_details": parsed.get("fats") or {},
            },
        ))
        await db.commit()
    else:
        if request.nutrition_estimate:
            parsed["calories_per_portion"] = request.nutrition_estimate.get("calories")
            parsed["macronutrients"] = {
                "carbohydrates": request.nutrition_estimate.get("carbohydrates"),
                "proteins": request.nutrition_estimate.get("proteins"),
                "fats": request.nutrition_estimate.get("fats"),
            }
            _apply_model_nutrition(parsed, request.nutrition_estimate)
        parsed["estimated"] = True
        parsed["nutrition_selected_source"] = "Apple on-device estimate" if request.nutrition_estimate else "Backend heuristic estimate"
        parsed["nutrition_decision"] = "No USDA catalog match was found; using the available estimate."
        parsed["user_notes"] = parsed["nutrition_decision"]
    return {
        "result": "success",
        "food_name_list_response": parsed,
    }


@app.get("/nutrition-comparisons/summary/")
async def nutrition_comparison_summary(
    limit: int = Query(default=50, ge=1, le=200),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rows = (await db.execute(
        select(NutritionEstimateComparison)
        .where(NutritionEstimateComparison.user_id == user.id)
        .order_by(NutritionEstimateComparison.created_at.desc())
        .limit(limit)
    )).scalars().all()
    total = await db.scalar(
        select(func.count(NutritionEstimateComparison.id))
        .where(NutritionEstimateComparison.user_id == user.id)
    ) or 0
    average = await db.scalar(
        select(func.avg(NutritionEstimateComparison.match_percent))
        .where(NutritionEstimateComparison.user_id == user.id)
    )
    usda_selected = await db.scalar(
        select(func.count(NutritionEstimateComparison.id)).where(
            NutritionEstimateComparison.user_id == user.id,
            NutritionEstimateComparison.selected_source.in_(["USDA FoodData Central", "Open Food Facts"]),
        )
    ) or 0
    return {
        "total_comparisons": total,
        "average_match_percent": round(float(average), 1) if average is not None else None,
        "usda_selected_count": usda_selected,
        "items": [
            {
                "food_name": row.food_name,
                "match_percent": row.match_percent,
                "selected_source": row.selected_source,
                "estimate_values": row.estimate_values,
                "usda_values": row.usda_values,
                "selected_values": row.selected_values,
                "created_at": row.created_at,
            }
            for row in rows
        ],
    }


def _serialize_food_entry(entry: FoodEntry) -> dict:
    return {
        "id": entry.id,
        "food_name": entry.food_name,
        "meal": entry.meal,
        "favorite": entry.favorite,
        "category": entry.category,
        "date": entry.date.replace(tzinfo=datetime.timezone.utc),
        "portion_size": entry.portion_size,
        "calories": entry.calories,
        "macronutrients": entry.macronutrients,
        "micronutrients": entry.micronutrients,
        "fiber_content": entry.fiber_content,
        "sugar": entry.sugar,
        "cholesterol": entry.cholesterol,
        "sodium": entry.sodium,
        "fats": entry.fats,
        "common_allergens": entry.common_allergens,
        "dietary_tags": entry.dietary_tags,
        "custom_recipes": entry.custom_recipes,
        "user_notes": entry.user_notes,
        "barcode_scanner": entry.barcode_scanner,
        "photo_upload": entry.photo_upload,
        "offline_mode": entry.offline_mode,
        "created_time": entry.created_time,
        "updated_time": entry.updated_time,
    }


def _utc_timestamp(value: datetime.datetime) -> datetime.datetime:
    # Diary timestamps are stored as UTC in a column without a time zone.
    if value.tzinfo is None:
        return value
    return value.astimezone(datetime.timezone.utc).replace(tzinfo=None)


def _diary_bound(value: str, *, end: bool = False) -> datetime.datetime:
    try:
        if len(value) == 10:
            day = datetime.date.fromisoformat(value)
            return datetime.datetime.combine(
                day, datetime.time.max if end else datetime.time.min
            )
        return _utc_timestamp(datetime.datetime.fromisoformat(value))
    except ValueError:
        raise HTTPException(status_code=422, detail="Enter a valid diary date.") from None


@app.post("/food-entry/", status_code=201, response_model=schema.FoodEntryRead)
async def create_food_entry(
    entry: schema.FoodEntryCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    payload = entry.model_dump(exclude_unset=True)
    payload["date"] = _utc_timestamp(
        entry.date or datetime.datetime.now(datetime.timezone.utc)
    )

    db_entry = FoodEntry(**payload, user_id=user.id)
    db.add(db_entry)
    await db.commit()
    await db.refresh(db_entry)
    return _serialize_food_entry(db_entry)


@app.get("/food-entries/", response_model=list[schema.FoodEntryRead])
async def list_food_entries(
    start_date: str | None = Query(default=None),
    end_date: str | None = Query(default=None),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    limit: int | None = Query(default=None, ge=1, le=100),
    search: str | None = Query(default=None, min_length=1, max_length=120),
    favorites: bool = False,
):
    query = (
        select(FoodEntry)
        .where(FoodEntry.user_id == user.id)
        .order_by(FoodEntry.date.desc(), FoodEntry.id.desc())
    )

    if start_date:
        query = query.where(FoodEntry.date >= _diary_bound(start_date))

    if end_date:
        query = query.where(FoodEntry.date <= _diary_bound(end_date, end=True))

    if search:
        query = query.where(FoodEntry.food_name.icontains(search, autoescape=True))
    if favorites:
        query = query.where(FoodEntry.favorite.is_(True))
    if limit is not None:
        query = query.limit(limit)
    result = await db.execute(query)
    return [_serialize_food_entry(entry) for entry in result.scalars().all()]


async def owned_food_entry(entry_id: int, user: User, db: AsyncSession) -> FoodEntry:
    entry = await db.scalar(
        select(FoodEntry)
        .where(FoodEntry.id == entry_id, FoodEntry.user_id == user.id)
        .with_for_update()
    )
    if entry is None:
        raise HTTPException(status_code=404, detail="Food entry not found.")
    return entry


@app.patch("/food-entries/{entry_id}", response_model=schema.FoodEntryRead)
async def update_food_entry(
    entry_id: int,
    changes: schema.FoodEntryUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    entry = await owned_food_entry(entry_id, user, db)
    values = changes.model_dump(exclude_unset=True)
    if "food_name" in values:
        if not changes.food_name or not changes.food_name.strip():
            raise HTTPException(status_code=422, detail="Enter a food name.")
        values["food_name"] = changes.food_name.strip()
    if "date" in values:
        if changes.date is None:
            raise HTTPException(status_code=422, detail="Choose an entry date.")
        values["date"] = _utc_timestamp(changes.date)
    for field, value in values.items():
        setattr(entry, field, value)
    entry.updated_time = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
    await db.commit()
    return _serialize_food_entry(entry)


@app.delete("/food-entries/{entry_id}", status_code=204)
async def delete_food_entry(
    entry_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    entry = await owned_food_entry(entry_id, user, db)
    await db.delete(entry)
    await db.commit()


@app.post("/food-entries/{entry_id}/repeat", status_code=201, response_model=schema.FoodEntryRead)
async def repeat_food_entry(
    entry_id: int,
    date: datetime.datetime,
    meal: schema.Meal | None = None,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    source = await owned_food_entry(entry_id, user, db)
    values = {
        column.name: getattr(source, column.name)
        for column in FoodEntry.__table__.columns
        if column.name not in {
            "id", "date", "meal", "favorite", "created_time", "updated_time", "created_by", "updated_by"
        }
    }
    entry = FoodEntry(**values, date=_utc_timestamp(date), meal=meal or source.meal)
    db.add(entry)
    await db.flush()
    await db.refresh(entry)
    result = _serialize_food_entry(entry)
    await db.commit()
    return result


@app.get("/goals/", response_model=schema.NutritionGoals)
async def get_goals(
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    return await db.get(NutritionGoal, user.id) or schema.NutritionGoals()


@app.put("/goals/", response_model=schema.NutritionGoals)
async def save_goals(
    goals: schema.NutritionGoals,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    values = goals.model_dump()
    await db.execute(
        insert(NutritionGoal)
        .values(user_id=user.id, **values)
        .on_conflict_do_update(index_elements=["user_id"], set_=values)
    )
    await db.commit()
    return goals


@app.get("/weight/", response_model=list[schema.WeightEntry])
async def list_weight(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    limit: int = Query(default=90, ge=1, le=365),
):
    return (await db.scalars(
        select(WeightLog).where(WeightLog.user_id == user.id)
        .order_by(WeightLog.day.desc()).limit(limit)
    )).all()


@app.put("/weight/", response_model=schema.WeightEntry)
async def save_weight(
    entry: schema.WeightEntry,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await db.execute(
        insert(WeightLog)
        .values(user_id=user.id, **entry.model_dump())
        .on_conflict_do_update(
            index_elements=["user_id", "day"], set_={"kilograms": entry.kilograms}
        )
    )
    await db.commit()
    return entry


@app.delete("/weight/{day}", status_code=204)
async def delete_weight(
    day: datetime.date,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    entry = await db.get(WeightLog, (user.id, day))
    if entry is not None:
        await db.delete(entry)
        await db.commit()


@app.get("/health-sync/daily/", response_model=list[schema.HealthDailySummaryRead])
async def list_health_daily_summaries(
    start_day: datetime.date | None = None,
    end_day: datetime.date | None = None,
    platform: str | None = Query(default=None, pattern="^(ios|android)$"),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    today = datetime.date.today()
    start_day = start_day or today - datetime.timedelta(days=29)
    end_day = end_day or today
    if start_day > end_day or (end_day - start_day).days > 365:
        raise HTTPException(status_code=422, detail="Choose a date range of 366 days or less.")

    query = select(HealthDailySummary).where(
        HealthDailySummary.user_id == user.id,
        HealthDailySummary.day >= start_day,
        HealthDailySummary.day <= end_day,
    )
    if platform:
        query = query.where(HealthDailySummary.platform == platform)
    return (await db.scalars(query.order_by(HealthDailySummary.day.desc()))).all()


@app.put("/health-sync/daily/", response_model=schema.HealthSyncStatus)
async def sync_health_daily_summaries(
    batch: schema.HealthSyncBatch,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    now = datetime.datetime.now(datetime.timezone.utc)
    await db.execute(
        insert(HealthSyncConnection)
        .values(user_id=user.id, platform=batch.platform, enabled=True, consented_at=now, last_synced_at=now)
        .on_conflict_do_update(
            index_elements=["user_id", "platform"],
            set_={"enabled": True, "last_synced_at": now},
        )
    )
    values = [
        {
            "user_id": user.id,
            "platform": batch.platform,
            **summary.model_dump(),
            "updated_at": now,
        }
        for summary in batch.summaries
    ]
    if values:
        await db.execute(
            insert(HealthDailySummary)
            .values(values)
            .on_conflict_do_update(
                index_elements=["user_id", "platform", "day"],
                set_={
                    "steps": insert(HealthDailySummary).excluded.steps,
                    "active_energy_kcal": insert(HealthDailySummary).excluded.active_energy_kcal,
                    "exercise_minutes": insert(HealthDailySummary).excluded.exercise_minutes,
                    "weight_kg": insert(HealthDailySummary).excluded.weight_kg,
                    "updated_at": now,
                },
            )
        )
    await db.commit()
    return schema.HealthSyncStatus(
        platform=batch.platform,
        enabled=True,
        consented_at=now,
        last_synced_at=now,
    )


@app.get("/health-sync/workouts/", response_model=list[schema.HealthWorkoutRead])
async def list_health_workouts(
    platform: str | None = Query(default=None, pattern="^(ios|android)$"),
    limit: int = Query(default=100, ge=1, le=500),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    query = select(HealthWorkout).where(HealthWorkout.user_id == user.id)
    if platform:
        query = query.where(HealthWorkout.platform == platform)
    return (await db.scalars(query.order_by(HealthWorkout.start_at.desc()).limit(limit))).all()


@app.put("/health-sync/workouts/", response_model=schema.HealthSyncStatus)
async def sync_health_workouts(
    batch: schema.HealthWorkoutBatch,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    now = datetime.datetime.now(datetime.timezone.utc)
    await db.execute(
        insert(HealthSyncConnection)
        .values(user_id=user.id, platform=batch.platform, enabled=True, consented_at=now, last_synced_at=now)
        .on_conflict_do_update(
            index_elements=["user_id", "platform"],
            set_={"enabled": True, "last_synced_at": now},
        )
    )
    values = [
        {
            "user_id": user.id,
            "platform": batch.platform,
            **workout.model_dump(),
            "updated_at": now,
        }
        for workout in batch.workouts
    ]
    if values:
        await db.execute(
            insert(HealthWorkout)
            .values(values)
            .on_conflict_do_update(
                index_elements=["user_id", "platform", "workout_id"],
                set_={
                    "activity_type": insert(HealthWorkout).excluded.activity_type,
                    "start_at": insert(HealthWorkout).excluded.start_at,
                    "end_at": insert(HealthWorkout).excluded.end_at,
                    "duration_seconds": insert(HealthWorkout).excluded.duration_seconds,
                    "active_energy_kcal": insert(HealthWorkout).excluded.active_energy_kcal,
                    "distance_m": insert(HealthWorkout).excluded.distance_m,
                    "source_name": insert(HealthWorkout).excluded.source_name,
                    "updated_at": now,
                },
            )
        )
    await db.commit()
    return schema.HealthSyncStatus(
        platform=batch.platform,
        enabled=True,
        consented_at=now,
        last_synced_at=now,
    )


@app.delete("/health-sync/{platform}/", status_code=204)
async def disconnect_health_sync(
    platform: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if platform not in {"ios", "android"}:
        raise HTTPException(status_code=422, detail="Unsupported health platform.")
    await db.execute(delete(HealthDailySummary).where(
        HealthDailySummary.user_id == user.id,
        HealthDailySummary.platform == platform,
    ))
    await db.execute(delete(HealthWorkout).where(
        HealthWorkout.user_id == user.id,
        HealthWorkout.platform == platform,
    ))
    await db.execute(delete(HealthSyncConnection).where(
        HealthSyncConnection.user_id == user.id,
        HealthSyncConnection.platform == platform,
    ))
    await db.commit()


@app.get("/diary-activity/", response_model=list[schema.ActivityRead])
async def list_activity(
    day: datetime.date,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return (await db.scalars(
        select(DiaryActivity)
        .where(DiaryActivity.user_id == user.id, DiaryActivity.day == day)
        .order_by(DiaryActivity.id.desc())
    )).all()


@app.post("/diary-activity/", status_code=201, response_model=schema.ActivityRead)
async def save_activity(
    entry: schema.ActivityEntry,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    activity = DiaryActivity(**entry.model_dump(), user_id=user.id)
    db.add(activity)
    await db.commit()
    return activity


@app.delete("/diary-activity/{activity_id}", status_code=204)
async def delete_activity(
    activity_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    activity = await db.get(DiaryActivity, activity_id)
    if activity is None or activity.user_id != user.id:
        raise HTTPException(status_code=404, detail="Diary activity not found.")
    await db.delete(activity)
    await db.commit()


def _meal_snapshot(entry: FoodEntry) -> dict:
    return schema.FoodEntryCreate.model_validate(
        _serialize_food_entry(entry)
    ).model_dump(mode="json", exclude={"date", "meal"})


def _meal_payload(meal: SavedMeal | PlannedMeal) -> dict:
    payload = {
        "id": meal.id, "name": meal.name, "items": meal.items, "servings": meal.servings,
    }
    if isinstance(meal, SavedMeal):
        payload["instructions"] = meal.instructions
        metadata = (meal.items[0].get("custom_recipes") or {}) if meal.items else {}
        payload["source_url"] = metadata.get("source_url")
        payload["source_label"] = metadata.get("source_label")
    return payload


def _finite_number(value: object) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _saved_meal_nutrition(meal: SavedMeal) -> dict[str, float | None]:
    totals: dict[str, float] = {"calories": 0, "proteins": 0, "carbohydrates": 0, "fats": 0}
    known = {key: False for key in totals}
    for item in meal.items:
        calories = _finite_number(item.get("calories"))
        if calories is not None:
            totals["calories"] += calories
            known["calories"] = True
        macros = item.get("macronutrients") or {}
        for key in ("proteins", "carbohydrates", "fats"):
            number = _finite_number(macros.get(key))
            if number is not None:
                totals[key] += number
                known[key] = True
    divisor = max(1, int(meal.servings or 1))
    return {
        key: totals[key] / divisor if known[key] else None
        for key in totals
    }


@app.get("/recipe-catalog/")
async def search_recipe_catalog(
    q: str | None = Query(default=None, max_length=120),
    category: str | None = Query(default=None, max_length=80),
    food_group: str | None = Query(default=None, max_length=40),
    max_calories: float | None = Query(default=None, gt=0, le=5000),
    min_rating: float | None = Query(default=None, ge=0, le=5),
    limit: int = Query(default=20, ge=1, le=30),
    offset: int = Query(default=0, ge=0, le=1000),
    _user: User = Depends(get_current_user),
):
    params = {
        key: value for key, value in {
            "q": q.strip() if q and q.strip() else None,
            "category": category,
            "food_group": food_group,
            "max_calories": max_calories,
            "min_rating": min_rating,
            "limit": limit,
            "offset": offset,
        }.items() if value is not None
    }
    return await search_catalog_recipes(params)


@app.get("/recipe-catalog/{slug}")
async def read_catalog_recipe(
    slug: str, _user: User = Depends(get_current_user)
):
    return await get_catalog_recipe(slug)


@app.get("/saved-meals/")
async def list_saved_meals(
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    meals = await db.scalars(
        select(SavedMeal).where(SavedMeal.user_id == user.id).order_by(SavedMeal.name, SavedMeal.id)
    )
    return [_meal_payload(meal) for meal in meals]


@app.post("/saved-meals/", status_code=201)
async def save_meal(
    request: schema.SaveMeal,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    name = request.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="Enter a meal name.")
    ids = list(dict.fromkeys(request.entry_ids))
    rows = await db.scalars(
        select(FoodEntry).where(FoodEntry.user_id == user.id, FoodEntry.id.in_(ids))
    )
    entries = {entry.id: entry for entry in rows}
    if len(entries) != len(ids):
        raise HTTPException(status_code=404, detail="One or more food entries are unavailable.")
    meal = SavedMeal(
        user_id=user.id, name=name, items=[_meal_snapshot(entries[key]) for key in ids],
        servings=request.servings, instructions=request.instructions,
    )
    db.add(meal)
    await db.commit()
    return _meal_payload(meal)


@app.post("/saved-meals/custom/", status_code=201)
async def save_custom_meal(
    request: schema.CustomMealCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    name = request.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="Enter a meal name.")

    source_url = request.source_url.strip() if request.source_url else None
    if source_url:
        parsed_source = urlsplit(source_url)
        if (
            parsed_source.scheme != "https"
            or parsed_source.netloc.lower() != "myplate.food"
            or not parsed_source.path.startswith("/recipes/")
        ):
            raise HTTPException(status_code=422, detail="Recipe source URL is not supported.")

    ingredients = [text.strip()[:300] for text in request.ingredients if text.strip()]
    servings = request.servings
    snapshot = {
        "food_name": name,
        "category": "recipe",
        "portion_size": {"amount": servings, "unit": "servings"},
        "calories": request.calories_per_serving * servings if request.calories_per_serving is not None else None,
        "macronutrients": {
            "proteins": request.proteins_per_serving * servings if request.proteins_per_serving is not None else None,
            "carbohydrates": request.carbohydrates_per_serving * servings if request.carbohydrates_per_serving is not None else None,
            "fats": request.fats_per_serving * servings if request.fats_per_serving is not None else None,
        },
        "custom_recipes": {
            "ingredients": ingredients,
            "source_url": source_url,
            "source_label": request.source_label.strip() if request.source_label else None,
        },
    }
    meal = SavedMeal(
        user_id=user.id,
        name=name,
        items=[snapshot],
        servings=servings,
        instructions=request.instructions.strip() if request.instructions else None,
    )
    db.add(meal)
    await db.commit()
    return _meal_payload(meal)


@app.delete("/saved-meals/{meal_id}", status_code=204)
async def delete_saved_meal(
    meal_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    meal = await db.get(SavedMeal, meal_id)
    if meal is None or meal.user_id != user.id:
        raise HTTPException(status_code=404, detail="Saved meal not found.")
    await db.delete(meal)
    await db.commit()


@app.get("/meal-plans/")
async def list_planned_meals(
    start: datetime.date,
    end: datetime.date,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if end < start or (end - start).days > 31:
        raise HTTPException(status_code=422, detail="Choose a date range of up to 32 days.")
    meals = await db.scalars(
        select(PlannedMeal)
        .where(PlannedMeal.user_id == user.id, PlannedMeal.day.between(start, end))
        .order_by(PlannedMeal.day, PlannedMeal.id)
    )
    return [
        {**_meal_payload(meal), "day": meal.day, "meal": meal.meal, "logged": meal.logged}
        for meal in meals
    ]


@app.post("/meal-plans/", status_code=201)
async def schedule_meal(
    request: schema.ScheduleMeal,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    saved = await db.get(SavedMeal, request.saved_meal_id)
    if saved is None or saved.user_id != user.id:
        raise HTTPException(status_code=404, detail="Saved meal not found.")
    planned = PlannedMeal(
        user_id=user.id, day=request.day, meal=request.meal, name=saved.name,
        items=[_scale_recipe_item(item, request.servings / saved.servings) for item in saved.items],
        servings=request.servings,
    )
    db.add(planned)
    await db.commit()
    return {"id": planned.id}


def _scale_recipe_item(item: dict, factor: float) -> dict:
    if factor == 1:
        return item

    def numeric(value):
        if isinstance(value, bool):
            return None
        try:
            return round(float(value) * factor, 4)
        except (ValueError, TypeError):
            return None

    scaled = {
        **item,
        "calories": numeric(item.get("calories")),
        "fiber_content": None,
        "cholesterol": None,
        "sodium": None,
    }
    portion = item.get("portion_size") or {}
    scaled["portion_size"] = {**portion, "amount": numeric(portion.get("amount"))}
    for group in ("macronutrients", "micronutrients", "fats", "sugar"):
        scaled[group] = {
            name: quantity
            for name, value in (item.get(group) or {}).items()
            if (quantity := numeric(value)) is not None
        }
    return scaled


def _plan_template_payload(template: SavedPlanTemplate) -> dict:
    return {"id": template.id, "name": template.name, "items": template.items}


@app.get("/saved-plan-templates/")
async def list_saved_plan_templates(
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    templates = await db.scalars(
        select(SavedPlanTemplate)
        .where(SavedPlanTemplate.user_id == user.id)
        .order_by(SavedPlanTemplate.name, SavedPlanTemplate.id)
    )
    return [_plan_template_payload(template) for template in templates]


@app.post("/saved-plan-templates/", status_code=201)
async def save_plan_template(
    request: schema.SavePlanTemplate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    name = request.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="Enter a plan name.")
    keys = [(item.day_offset, item.meal) for item in request.items]
    if len(set(keys)) != len(keys):
        raise HTTPException(status_code=422, detail="A plan can only have one meal in each day and slot.")
    meal_ids = {item.saved_meal_id for item in request.items}
    owned_meals = await db.scalars(
        select(SavedMeal).where(SavedMeal.user_id == user.id, SavedMeal.id.in_(meal_ids))
    )
    if {meal.id for meal in owned_meals} != meal_ids:
        raise HTTPException(status_code=404, detail="One or more saved meals are unavailable.")
    template = SavedPlanTemplate(
        user_id=user.id,
        name=name,
        items=[item.model_dump(mode="json") for item in request.items],
    )
    db.add(template)
    await db.commit()
    return _plan_template_payload(template)


@app.delete("/saved-plan-templates/{template_id}", status_code=204)
async def delete_saved_plan_template(
    template_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    template = await db.get(SavedPlanTemplate, template_id)
    if template is None or template.user_id != user.id:
        raise HTTPException(status_code=404, detail="Saved plan not found.")
    await db.delete(template)
    await db.commit()


@app.post("/saved-plan-templates/{template_id}/schedule")
async def schedule_plan_template(
    template_id: int,
    request: schema.ApplyPlanTemplate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    template = await db.scalar(
        select(SavedPlanTemplate).where(
            SavedPlanTemplate.id == template_id, SavedPlanTemplate.user_id == user.id,
        )
    )
    if template is None:
        raise HTTPException(status_code=404, detail="Saved plan not found.")
    saved_ids = {item["saved_meal_id"] for item in template.items}
    saved_rows = await db.scalars(
        select(SavedMeal).where(SavedMeal.user_id == user.id, SavedMeal.id.in_(saved_ids))
    )
    saved_by_id = {meal.id: meal for meal in saved_rows}
    if saved_by_id.keys() != saved_ids:
        raise HTTPException(status_code=409, detail="A saved meal in this plan was removed.")
    offsets = [item["day_offset"] for item in template.items]
    last_day = request.start + datetime.timedelta(days=max(offsets))
    existing = await db.scalars(
        select(PlannedMeal).where(
            PlannedMeal.user_id == user.id,
            PlannedMeal.day.between(request.start, last_day),
        )
    )
    occupied = {(item.day, item.meal) for item in existing}
    planned_rows = []
    for item in template.items:
        day = request.start + datetime.timedelta(days=item["day_offset"])
        slot = (day, item["meal"])
        if slot in occupied:
            raise HTTPException(
                status_code=409,
                detail="This plan overlaps meals already scheduled. Clear the conflicting slots first.",
            )
        saved = saved_by_id[item["saved_meal_id"]]
        planned = PlannedMeal(
            user_id=user.id,
            day=day,
            meal=item["meal"],
            name=saved.name,
            items=[_scale_recipe_item(row, item["servings"] / saved.servings) for row in saved.items],
            servings=item["servings"],
        )
        planned_rows.append(planned)
        occupied.add(slot)
    db.add_all(planned_rows)
    await db.commit()
    return {"scheduled": len(planned_rows)}


@app.post("/meal-plan-suggestions/")
async def create_meal_plan_suggestions(
    request: schema.PlanSuggestionRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    saved_rows = await db.scalars(
        select(SavedMeal).where(SavedMeal.user_id == user.id).order_by(SavedMeal.id)
    )
    exclusions = [value.strip().casefold() for value in request.exclude_ingredients if value.strip()]
    candidates = []
    for saved in saved_rows:
        nutrition = _saved_meal_nutrition(saved)
        if nutrition["calories"] is None:
            continue
        search_text = " ".join(
            [saved.name]
            + [str(item.get("food_name", "")) for item in saved.items]
            + [
                str(ingredient)
                for item in saved.items
                for ingredient in ((item.get("custom_recipes") or {}).get("ingredients") or [])
            ]
            + [
                str(allergen)
                for item in saved.items
                for allergen in (item.get("common_allergens") or [])
            ]
        ).casefold()
        if any(exclusion in search_text for exclusion in exclusions):
            continue
        candidates.append((saved, nutrition))
    if not candidates:
        raise HTTPException(
            status_code=409,
            detail="Save meals with calorie information before creating a suggested plan.",
        )

    last_day = request.start + datetime.timedelta(days=request.days - 1)
    existing = await db.scalars(
        select(PlannedMeal).where(
            PlannedMeal.user_id == user.id,
            PlannedMeal.day.between(request.start, last_day),
        )
    )
    occupied = {(item.day, item.meal) for item in existing}
    goals = await db.get(NutritionGoal, user.id)
    daily_calories = goals.calories if goals and goals.calories else None
    daily_targets = {
        "calories": daily_calories or 1800,
        "proteins": goals.proteins if goals else None,
        "carbohydrates": goals.carbohydrates if goals else None,
        "fats": goals.fats if goals else None,
    }
    slots = ("breakfast", "lunch", "dinner")
    used: dict[int, int] = {}
    planned_rows = []
    suggestion_rows = []
    for day_offset in range(request.days):
        day = request.start + datetime.timedelta(days=day_offset)
        selected_today: set[int] = set()
        for slot in slots:
            if (day, slot) in occupied:
                continue
            def score(candidate):
                saved, nutrition = candidate
                calorie_target = daily_targets["calories"] / len(slots)
                result = abs(nutrition["calories"] - calorie_target) / max(calorie_target, 1)
                for key in ("proteins", "carbohydrates", "fats"):
                    target = daily_targets[key]
                    actual = nutrition[key]
                    if target and actual is not None:
                        result += 0.25 * abs(actual - target / len(slots)) / max(target / len(slots), 5)
                result += used.get(saved.id, 0) * 0.08
                if saved.id in selected_today:
                    result += 0.5
                return result

            saved, nutrition = min(candidates, key=lambda candidate: (score(candidate), candidate[0].id))
            planned = PlannedMeal(
                user_id=user.id,
                day=day,
                meal=slot,
                name=saved.name,
                items=[_scale_recipe_item(row, 1 / saved.servings) for row in saved.items],
                servings=1,
            )
            planned_rows.append(planned)
            suggestion_rows.append({
                "day": day.isoformat(), "meal": slot, "name": saved.name,
                "calories": round(nutrition["calories"] or 0),
                "proteins": round(nutrition["proteins"] or 0),
                "carbohydrates": round(nutrition["carbohydrates"] or 0),
                "fats": round(nutrition["fats"] or 0),
            })
            occupied.add((day, slot))
            selected_today.add(saved.id)
            used[saved.id] = used.get(saved.id, 0) + 1
    if not planned_rows:
        raise HTTPException(status_code=409, detail="There are no empty meal slots in this date range.")
    db.add_all(planned_rows)
    await db.commit()
    return {
        "scheduled": len(planned_rows),
        "daily_calorie_goal": daily_calories,
        "used_default_calorie_target": daily_calories is None,
        "items": suggestion_rows,
        "note": "Suggestions use your saved meals and goals. Review ingredients and portions before following the plan.",
    }


@app.post("/meal-plans/{meal_id}/log")
async def log_planned_meal(
    meal_id: int,
    date: datetime.datetime,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    planned = await db.scalar(
        select(PlannedMeal)
        .where(PlannedMeal.id == meal_id, PlannedMeal.user_id == user.id)
        .with_for_update()
    )
    if planned is None:
        raise HTTPException(status_code=404, detail="Planned meal not found.")
    if not planned.logged:
        for item in planned.items:
            db.add(FoodEntry(**item, user_id=user.id, date=_utc_timestamp(date), meal=planned.meal))
        planned.logged = True
        await db.commit()
    return {"logged": True}


@app.delete("/meal-plans/{meal_id}", status_code=204)
async def delete_planned_meal(
    meal_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    meal = await db.get(PlannedMeal, meal_id)
    if meal is None or meal.user_id != user.id:
        raise HTTPException(status_code=404, detail="Planned meal not found.")
    await db.delete(meal)
    await db.commit()


@app.get("/grocery-checks/")
async def list_grocery_checks(
    week_start: datetime.date,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return (await db.scalars(
        select(GroceryCheck.item_key).where(
            GroceryCheck.user_id == user.id, GroceryCheck.week_start == week_start,
        )
    )).all()


@app.put("/grocery-checks/")
async def save_grocery_check(
    check: schema.GroceryCheckUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if check.checked:
        await db.execute(
            insert(GroceryCheck)
            .values(user_id=user.id, week_start=check.week_start, item_key=check.item_key)
            .on_conflict_do_nothing()
        )
    elif row := await db.get(GroceryCheck, (user.id, check.week_start, check.item_key)):
        await db.delete(row)
    await db.commit()
    return check


@app.get("/fasting/", response_model=list[schema.FastRead])
async def list_fast_sessions(
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    return (await db.scalars(
        select(FastSession).where(FastSession.user_id == user.id)
        .order_by(FastSession.started_at.desc()).limit(30)
    )).all()


@app.post("/fasting/", status_code=201, response_model=schema.FastRead)
async def start_fast(
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    fast = FastSession(user_id=user.id, started_at=datetime.datetime.now(datetime.timezone.utc))
    db.add(fast)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail="A timer is already running.") from None
    return fast


@app.patch("/fasting/{fast_id}", response_model=schema.FastRead)
async def end_fast(
    fast_id: int,
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db),
):
    fast = await db.scalar(
        select(FastSession).where(FastSession.id == fast_id, FastSession.user_id == user.id)
        .with_for_update()
    )
    if fast is None:
        raise HTTPException(status_code=404, detail="Fasting session not found.")
    if fast.ended_at is None:
        fast.ended_at = datetime.datetime.now(datetime.timezone.utc)
        await db.commit()
    return fast
# routes_openfood.py
from typing import Dict, Any

from fastapi import APIRouter, Depends, HTTPException, status, Response
from sqlalchemy.orm import Session

# Models you already defined
from backend.models import (
    Product as SAProduct,
    ProductIngredient,
    ProductImage,
    ProductPackaging,
)
from backend.schema import ProductEnvelope

router = APIRouter(prefix="/api/openfood", tags=["openfoodfacts"])


def _upsert_openfood_product(
    db: Session, payload: Dict[str, Any]
) -> tuple[SAProduct, bool]:
    """
    Upsert a product from an OpenFoodFacts-like payload.
    Returns (row, created_bool).
    """
    try:
        env = ProductEnvelope.model_validate(payload)
    except Exception as e:
        raise HTTPException(status_code=422, detail=f"Invalid payload: {e}")

    p = env.product

    created = False
    row = db.get(SAProduct, p.code)
    if row is None:
        row = SAProduct(code=p.code)
        db.add(row)
        created = True

    # --- map scalar fields ---
    row.id = p.id
    row.product_name = p.product_name
    row.brands = p.brands
    row.quantity = p.quantity
    row.countries = p.countries
    row.lang = p.lang
    row.lc = p.lc
    row.created_t = p.created_t
    row.last_modified_t = p.last_modified_t
    row.last_updated_t = p.last_updated_t
    row.rev = p.rev
    row.complete = p.complete
    row.completeness = p.completeness

    # images (flat)
    row.image_url = p.image_url
    row.image_small_url = p.image_small_url
    row.image_thumb_url = p.image_thumb_url
    row.image_front_url = p.image_front_url
    row.image_ingredients_url = p.image_ingredients_url
    row.image_nutrition_url = p.image_nutrition_url

    # json blobs
    row.nutriments = p.nutriments.model_dump(by_alias=True) if p.nutriments else None
    row.nutrient_levels = p.nutrient_levels
    row.nutriscore = p.nutriscore.model_dump(by_alias=True) if p.nutriscore else None
    row.nutriscore_grade = p.nutriscore_grade
    row.nutriscore_score = p.nutriscore_score

    row.ecoscore_data = (
        p.ecoscore_data.model_dump(by_alias=True) if p.ecoscore_data else None
    )
    row.ecoscore_grade = p.ecoscore_grade
    row.ecoscore_score = p.ecoscore_score

    # tags
    row.categories_tags = p.categories_tags
    row.countries_tags = p.countries_tags
    row.brands_tags = p.brands_tags
    row.editors_tags = p.editors_tags
    row.data_sources_tags = p.data_sources_tags
    row.misc_tags = p.misc_tags
    row.popularity_tags = p.popularity_tags
    row.states_tags = p.states_tags
    row.packaging_tags = p.packaging_tags
    row.packaging_materials_tags = p.packaging_materials_tags
    row.packaging_shapes_tags = p.packaging_shapes_tags

    # allergens/traces
    row.allergens = p.allergens
    row.allergens_tags = p.allergens_tags
    row.traces = p.traces
    row.traces_tags = p.traces_tags

    # blobs
    row.selected_images = (
        p.selected_images.model_dump(by_alias=True) if p.selected_images else None
    )
    row.images_raw = {k: v.model_dump() for k, v in (p.images or {}).items()} or None
    # keep anything else for future-proofing
    row.extra_blob = p.extra_blob or {}

    # --- replace child collections ---
    row.ingredients.clear()
    if p.ingredients:
        for ing in p.ingredients:
            row.ingredients.append(
                ProductIngredient(
                    ingredient_id=ing.id,
                    text=ing.text,
                    rank=ing.rank,
                    percent_estimate=ing.percent_estimate,
                    percent_min=(
                        None if ing.percent_min is None else str(ing.percent_min)
                    ),
                    percent_max=(
                        None if ing.percent_max is None else str(ing.percent_max)
                    ),
                    processing=ing.processing,
                    vegan=ing.vegan,
                    vegetarian=ing.vegetarian,
                    ciqual_food_code=ing.ciqual_food_code,
                    ciqual_proxy_food_code=ing.ciqual_proxy_food_code,
                    ecobalyse_code=ing.ecobalyse_code,
                    from_palm_oil=ing.from_palm_oil,
                    is_in_taxonomy=ing.is_in_taxonomy,
                    extra_blob={},
                )
            )

    row.packagings.clear()
    if p.packagings:
        for pk in p.packagings:
            row.packagings.append(
                ProductPackaging(
                    material=pk.material,
                    shape=pk.shape,
                    food_contact=pk.food_contact,
                    environmental_score_material_score=pk.environmental_score_material_score,
                    environmental_score_shape_ratio=pk.environmental_score_shape_ratio,
                    non_recyclable_and_non_biodegradable=(
                        None
                        if pk.non_recyclable_and_non_biodegradable is None
                        else str(pk.non_recyclable_and_non_biodegradable)
                    ),
                    extra_blob={},
                )
            )

    row.image_entries.clear()
    if p.images:
        for key, img in p.images.items():
            row.image_entries.append(
                ProductImage(
                    key=key,
                    img_meta=img.model_dump(),
                    uploader=img.uploader,
                    uploaded_t=img.uploaded_t,
                )
            )

    db.flush()
    return row, created


@router.post("/food-entry/", status_code=status.HTTP_201_CREATED)
def ingest_openfood_product(
    payload: Dict[str, Any],
    response: Response,
    db: Session = Depends(get_db),
):
    """
    Ingest/Upsert a full OpenFoodFacts product JSON.
    - 201 Created on first insert
    - 200 OK on update
    """
    try:
        row, created = _upsert_openfood_product(db, payload)
        db.commit()
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to upsert product: {e}")

    if not created:
        response.status_code = status.HTTP_200_OK

    # Optional Location header
    response.headers["Location"] = f"/api/openfood/products/{row.code}"

    # Return a compact view; you can swap to a Pydantic response_model if you want
    return {
        "code": row.code,
        "product_name": row.product_name,
        "brands": row.brands,
        "nutriscore_grade": row.nutriscore_grade,
        "ecoscore_grade": row.ecoscore_grade,
        "created": created,
    }
