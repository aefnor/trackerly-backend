import hashlib
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, validator
from datetime import date as calendar_date, datetime


class UserSignIn(BaseModel):
    email: str
    password: str = Field(min_length=1, max_length=1024)


class User(BaseModel):
    username: str = Field(max_length=80)
    password: str = Field(min_length=1, max_length=1024)
    password_hash: Optional[str] = None
    email: str = Field(max_length=254)
    first_name: str = Field(max_length=80)
    last_name: str = Field(max_length=80)

    # @validator("username")
    # def username_must_contain_underscore(cls, v):
    #     if "_" not in v:
    #         raise ValueError("must contain an underscore")
    #     return v

    # hash the password
    # @validator("password")
    # def hash_password(cls, v):
    #     return hashlib.sha256(v.encode()).hexdigest()

    class Config:
        orm_mode = True


class UserRead(BaseModel):
    id: int
    username: str
    email: str
    first_name: str
    last_name: str
    created_by: Optional[str] = None
    created_time: Optional[datetime] = None
    updated_by: Optional[str] = None
    updated_time: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class ProfileUpdate(BaseModel):
    username: str = Field(min_length=1, max_length=80)
    first_name: str = Field(min_length=1, max_length=80)
    last_name: str = Field(min_length=1, max_length=80)


Meal = Literal["breakfast", "lunch", "dinner", "snack"]


class FoodEntryBase(BaseModel):
    food_name: str
    meal: Optional[Meal] = None
    category: Optional[str] = None
    date: Optional[datetime] = None
    portion_size: Optional[Dict[str, Any]] = None
    calories: Optional[float] = None
    macronutrients: Optional[Dict[str, Any]] = None
    micronutrients: Optional[Dict[str, Any]] = None

    # Core nutrition tracking
    fiber_content: Optional[str] = None
    sugar: Optional[Dict[str, Any]] = None
    cholesterol: Optional[str] = None
    sodium: Optional[str] = None
    fats: Optional[Dict[str, Any]] = None

    # Additional features
    common_allergens: Optional[List[str]] = None
    dietary_tags: Optional[List[str]] = None
    custom_recipes: Optional[Dict[str, Any]] = None
    user_notes: Optional[str] = None

    # App features
    barcode_scanner: Optional[str] = None
    photo_upload: Optional[str] = None
    offline_mode: Optional[bool] = None

    class Config:
        orm_mode = True


class FoodEntryCreate(FoodEntryBase):
    pass


class FoodEntryUpdate(BaseModel):
    food_name: Optional[str] = Field(default=None, min_length=1)
    meal: Optional[Meal] = None
    date: Optional[datetime] = None
    portion_size: Optional[Dict[str, Any]] = None
    calories: Optional[float] = Field(default=None, ge=0, allow_inf_nan=False)
    macronutrients: Optional[Dict[str, Any]] = None
    micronutrients: Optional[Dict[str, Any]] = None
    favorite: bool = False


class FoodEntryRead(FoodEntryBase):
    id: int
    favorite: bool = False
    created_time: Optional[datetime] = None
    updated_time: Optional[datetime] = None


class NutritionGoals(BaseModel):
    calories: Optional[float] = Field(default=None, gt=0, allow_inf_nan=False)
    proteins: Optional[float] = Field(default=None, gt=0, allow_inf_nan=False)
    carbohydrates: Optional[float] = Field(default=None, gt=0, allow_inf_nan=False)
    fats: Optional[float] = Field(default=None, gt=0, allow_inf_nan=False)

    model_config = ConfigDict(from_attributes=True)


class WeightEntry(BaseModel):
    day: calendar_date
    kilograms: float = Field(gt=0, allow_inf_nan=False)

    model_config = ConfigDict(from_attributes=True)


class HealthDailySummary(BaseModel):
    day: calendar_date
    steps: Optional[int] = Field(default=None, ge=0, le=300000)
    active_energy_kcal: Optional[float] = Field(default=None, ge=0, le=30000, allow_inf_nan=False)
    exercise_minutes: Optional[float] = Field(default=None, ge=0, le=1440, allow_inf_nan=False)
    weight_kg: Optional[float] = Field(default=None, gt=0, le=1000, allow_inf_nan=False)

    @field_validator("steps", mode="before")
    @classmethod
    def round_step_count(cls, value):
        # HealthKit may return a fractional aggregate even though steps are counts.
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return round(value)
        return value


class HealthDailySummaryRead(HealthDailySummary):
    platform: Literal["ios", "android"]
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class HealthSyncBatch(BaseModel):
    platform: Literal["ios", "android"]
    summaries: List[HealthDailySummary] = Field(max_length=60)


class HealthWorkoutEntry(BaseModel):
    workout_id: str = Field(min_length=1, max_length=64)
    activity_type: str = Field(min_length=1, max_length=64)
    start_at: datetime
    end_at: datetime
    duration_seconds: float = Field(ge=0, le=86400, allow_inf_nan=False)
    active_energy_kcal: Optional[float] = Field(default=None, ge=0, le=10000, allow_inf_nan=False)
    distance_m: Optional[float] = Field(default=None, ge=0, le=1000000, allow_inf_nan=False)
    source_name: Optional[str] = Field(default=None, max_length=128)


class HealthWorkoutRead(HealthWorkoutEntry):
    platform: Literal["ios", "android"]
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class HealthWorkoutBatch(BaseModel):
    platform: Literal["ios", "android"]
    workouts: List[HealthWorkoutEntry] = Field(max_length=500)


class HealthSyncStatus(BaseModel):
    platform: Literal["ios", "android"]
    enabled: bool
    consented_at: datetime
    last_synced_at: Optional[datetime] = None


class ActivityEntry(BaseModel):
    day: calendar_date
    kind: Literal["water", "exercise"]
    label: str = Field(min_length=1, max_length=100)
    amount: float = Field(gt=0, le=10000, allow_inf_nan=False)


class ActivityRead(ActivityEntry):
    id: int
    model_config = ConfigDict(from_attributes=True)


class SaveMeal(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    entry_ids: list[int] = Field(min_length=1, max_length=40)
    servings: int = Field(default=1, ge=1, le=100)
    instructions: Optional[str] = Field(default=None, max_length=4000)


class CustomMealCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    servings: int = Field(default=1, ge=1, le=100)
    calories_per_serving: Optional[float] = Field(default=None, ge=0, allow_inf_nan=False)
    proteins_per_serving: Optional[float] = Field(default=None, ge=0, allow_inf_nan=False)
    carbohydrates_per_serving: Optional[float] = Field(default=None, ge=0, allow_inf_nan=False)
    fats_per_serving: Optional[float] = Field(default=None, ge=0, allow_inf_nan=False)
    ingredients: list[str] = Field(default_factory=list, max_length=40)
    instructions: Optional[str] = Field(default=None, max_length=4000)
    source_url: Optional[str] = Field(default=None, max_length=500)
    source_label: Optional[str] = Field(default=None, max_length=200)


class PlanTemplateItem(BaseModel):
    day_offset: int = Field(ge=0, le=6)
    meal: Meal
    saved_meal_id: int = Field(gt=0)
    servings: float = Field(default=1, gt=0, le=100, allow_inf_nan=False)


class SavePlanTemplate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    items: list[PlanTemplateItem] = Field(min_length=1, max_length=28)


class ApplyPlanTemplate(BaseModel):
    start: calendar_date


class PlanSuggestionRequest(BaseModel):
    start: calendar_date
    days: int = Field(default=7, ge=1, le=7)
    exclude_ingredients: list[str] = Field(default_factory=list, max_length=30)


class ScheduleMeal(BaseModel):
    saved_meal_id: int
    day: calendar_date
    meal: Meal
    servings: float = Field(default=1, gt=0, le=100, allow_inf_nan=False)


class GroceryCheckUpdate(BaseModel):
    week_start: calendar_date
    item_key: str = Field(min_length=1, max_length=500)
    checked: bool


class FastRead(BaseModel):
    id: int
    started_at: datetime
    ended_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class TextRequest(BaseModel):
    sentence: str
    nutrition_estimate: Optional[Dict[str, float]] = None


class UserForgotPassword(BaseModel):
    email: str


# ---- Leaf / nested helpers ----


class ImageSizes(BaseModel):
    model_config = ConfigDict(extra="allow")
    # Common resolutions appear repeatedly; keep flexible for others
    size_100: Optional[Dict[str, int]] = Field(default=None, alias="100")
    size_200: Optional[Dict[str, int]] = Field(default=None, alias="200")
    size_400: Optional[Dict[str, int]] = Field(default=None, alias="400")
    full: Optional[Dict[str, int]] = None


class ImageEntry(BaseModel):
    model_config = ConfigDict(extra="allow")
    sizes: Optional[ImageSizes] = None
    uploaded_t: Optional[int] = None
    uploader: Optional[str] = None
    rev: Optional[str] = None
    imgid: Optional[str] = None
    coordinates_image_size: Optional[str] = None
    x1: Optional[int] = None
    x2: Optional[int] = None
    y1: Optional[int] = None
    y2: Optional[int] = None


class SelectedImageVariant(BaseModel):
    en: Optional[str] = None


class SelectedImageGroup(BaseModel):
    display: Optional[SelectedImageVariant] = None
    small: Optional[SelectedImageVariant] = None
    thumb: Optional[SelectedImageVariant] = None


class SelectedImages(BaseModel):
    front: Optional[SelectedImageGroup] = None
    ingredients: Optional[SelectedImageGroup] = None
    nutrition: Optional[SelectedImageGroup] = None


class Ingredient(BaseModel):
    id: Optional[str] = None
    text: Optional[str] = None
    rank: Optional[int] = None
    percent_estimate: Optional[float] = None
    percent_min: Optional[float | str] = None
    percent_max: Optional[float | str] = None
    processing: Optional[str] = None
    vegan: Optional[str] = None
    vegetarian: Optional[str] = None
    ciqual_food_code: Optional[str] = None
    ciqual_proxy_food_code: Optional[str] = None
    ecobalyse_code: Optional[str] = None
    from_palm_oil: Optional[str] = None
    is_in_taxonomy: Optional[int] = None


class Nutriments(BaseModel):
    model_config = ConfigDict(extra="allow")
    # Strongly type the common ones; leave the rest flexible via extra="allow"
    energy_kcal_100g: Optional[float] = Field(None, alias="energy-kcal_100g")
    energy_kcal_serving: Optional[float] = Field(None, alias="energy-kcal_serving")
    energy_kcal: Optional[float] = Field(None, alias="energy-kcal")
    energy_100g: Optional[float] = Field(None, alias="energy_100g")
    energy_serving: Optional[float] = Field(None, alias="energy_serving")
    fat_100g: Optional[float] = Field(None, alias="fat_100g")
    saturated_fat_100g: Optional[float] = Field(None, alias="saturated-fat_100g")
    carbohydrates_100g: Optional[float] = Field(None, alias="carbohydrates_100g")
    sugars_100g: Optional[float] = Field(None, alias="sugars_100g")
    fiber_100g: Optional[float] = Field(None, alias="fiber_100g")
    proteins_100g: Optional[float] = Field(None, alias="proteins_100g")
    salt_100g: Optional[float] = Field(None, alias="salt_100g")
    sodium_100g: Optional[float] = Field(None, alias="sodium_100g")
    # Serving fields
    fat_serving: Optional[float] = Field(None, alias="fat_serving")
    saturated_fat_serving: Optional[float] = Field(None, alias="saturated-fat_serving")
    carbohydrates_serving: Optional[float] = Field(None, alias="carbohydrates_serving")
    sugars_serving: Optional[float] = Field(None, alias="sugars_serving")
    fiber_serving: Optional[float] = Field(None, alias="fiber_serving")
    proteins_serving: Optional[float] = Field(None, alias="proteins_serving")
    salt_serving: Optional[float] = Field(None, alias="salt_serving")
    sodium_serving: Optional[float] = Field(None, alias="sodium_serving")


class NutriScore2021(BaseModel):
    model_config = ConfigDict(extra="allow")
    grade: Optional[str] = None
    score: Optional[int] = None
    data: Optional[Dict[str, Any]] = None


class NutriScore2023(BaseModel):
    model_config = ConfigDict(extra="allow")
    grade: Optional[str] = None
    score: Optional[int] = None
    data: Optional[Dict[str, Any]] = None


class NutriScore(BaseModel):
    model_config = ConfigDict(extra="allow")
    score_2021: Optional[NutriScore2021] = Field(None, alias="2021")
    score_2023: Optional[NutriScore2023] = Field(None, alias="2023")


class PackagingEntry(BaseModel):
    material: Optional[str] = None
    shape: Optional[str] = None
    food_contact: Optional[int] = None
    environmental_score_material_score: Optional[float] = None
    environmental_score_shape_ratio: Optional[float] = None
    non_recyclable_and_non_biodegradable: Optional[str | int] = None


class EcoScoreData(BaseModel):
    model_config = ConfigDict(extra="allow")
    grade: Optional[str] = None
    score: Optional[int] = None
    agribalyse: Optional[Dict[str, Any]] = None
    adjustments: Optional[Dict[str, Any]] = None
    previous_data: Optional[Dict[str, Any]] = None
    scores: Optional[Dict[str, int]] = None
    grades: Optional[Dict[str, str]] = None
    missing: Optional[Dict[str, Any]] = None
    status: Optional[str] = None


class Product(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="allow")

    # Required identifiers
    id: Optional[str] = None
    code: str

    # Common scalar/meta
    product_name: Optional[str] = None
    brands: Optional[str] = None
    quantity: Optional[str] = None
    countries: Optional[str] = None
    lang: Optional[str] = None
    lc: Optional[str] = None
    created_t: Optional[int] = None
    last_modified_t: Optional[int] = None
    last_updated_t: Optional[int] = None
    rev: Optional[int] = None
    complete: Optional[int] = None
    completeness: Optional[float] = None

    # Nutrition / scoring
    nutriments: Optional[Nutriments] = None
    nutrient_levels: Optional[Dict[str, str]] = None
    nutriscore: Optional[NutriScore] = None
    nutriscore_grade: Optional[str] = None
    nutriscore_score: Optional[int] = None
    nutriments_raw: Optional[Dict[str, Any]] = Field(
        None, alias="nutriments"
    )  # full blob already covered

    ecoscore_data: Optional[EcoScoreData] = None
    ecoscore_grade: Optional[str] = None
    ecoscore_score: Optional[int] = None

    # Ingredients
    ingredients_text: Optional[str] = None
    ingredients_text_en: Optional[str] = None
    ingredients: Optional[List[Ingredient]] = None
    ingredients_n: Optional[int] = None
    ingredients_analysis: Optional[Dict[str, List[str]]] = None
    allergens: Optional[str] = None
    allergens_tags: Optional[List[str]] = None
    traces: Optional[str] = None
    traces_tags: Optional[List[str]] = None

    # Images
    image_url: Optional[str] = None
    image_small_url: Optional[str] = None
    image_thumb_url: Optional[str] = None
    selected_images: Optional[SelectedImages] = None
    images: Optional[Dict[str, ImageEntry]] = None
    image_front_url: Optional[str] = None
    image_ingredients_url: Optional[str] = None
    image_nutrition_url: Optional[str] = None

    # Tags/arrays (keep as lists)
    categories: Optional[str] = None
    categories_tags: Optional[List[str]] = None
    countries_tags: Optional[List[str]] = None
    brands_tags: Optional[List[str]] = None
    editors_tags: Optional[List[str]] = None
    data_sources_tags: Optional[List[str]] = None
    misc_tags: Optional[List[str]] = None
    popularity_tags: Optional[List[str]] = None
    states_tags: Optional[List[str]] = None
    pnns_groups_1: Optional[str] = None
    pnns_groups_2: Optional[str] = None

    # Packaging
    packaging: Optional[str] = None
    packagings: Optional[List[PackagingEntry]] = None
    packaging_tags: Optional[List[str]] = None
    packaging_materials_tags: Optional[List[str]] = None
    packaging_shapes_tags: Optional[List[str]] = None

    # Everything else (future-proof)
    extra_blob: Dict[str, Any] = Field(default_factory=dict)

    @classmethod
    def from_openfoodfacts(cls, d: Dict[str, Any]) -> "Product":
        # Peel off known top-level product dict; keep the rest in extra_blob
        raw = dict(d)  # shallow copy
        # Known fields are those declared above; shove unknowns into extra_blob
        known = {k for k in cls.model_fields}
        extra = {k: v for k, v in raw.items() if k not in known}
        raw["extra_blob"] = extra
        return cls.model_validate(raw)


class ProductEnvelope(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="allow")

    code: str
    status: int
    status_verbose: Optional[str] = None
    product: Product
