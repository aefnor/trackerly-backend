from __future__ import annotations

from sqlalchemy import (
    Column,
    Integer,
    String,
    Float,
    JSON,
    Boolean,
    DateTime,
    Date,
    ForeignKey,
    Index,
)
from sqlalchemy.orm import declarative_base, declared_attr
from sqlalchemy.sql import func

Base = declarative_base()


class StandardColMixin(object):
    @declared_attr
    def __tablename__(cls):
        return cls.__name__.lower()

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    updated_by = Column(String, nullable=True)
    created_by = Column(String, nullable=True)
    updated_time = Column(DateTime, nullable=True, default=func.now())
    created_time = Column(DateTime, nullable=True, default=func.now())


class FoodEntry(StandardColMixin, Base):
    __table_args__ = (Index("ix_foodentry_user_date", "user_id", "date", "id"),)

    user_id = Column(Integer, ForeignKey("user.id"), nullable=True)
    meal = Column(String(12), nullable=True)
    favorite = Column(Boolean, nullable=False, default=False, server_default="false")
    food_name = Column(String, nullable=False)
    category = Column(String, nullable=True)
    date = Column(DateTime, default=func.now(), nullable=False)
    portion_size = Column(JSON, nullable=True)
    calories = Column(Float, nullable=True)
    macronutrients = Column(JSON, nullable=True)
    micronutrients = Column(JSON, nullable=True)
    fiber_content = Column(String, nullable=True)
    sugar = Column(JSON, nullable=True)
    cholesterol = Column(String, nullable=True)
    sodium = Column(String, nullable=True)
    fats = Column(JSON, nullable=True)
    common_allergens = Column(JSON, nullable=True)
    dietary_tags = Column(JSON, nullable=True)
    custom_recipes = Column(JSON, nullable=True)
    favorite_foods = Column(JSON, nullable=True)
    user_notes = Column(String, nullable=True)
    barcode_scanner = Column(String, nullable=True)
    photo_upload = Column(String, nullable=True)
    ingredient_breakdown = Column(JSON, nullable=True)
    historical_data = Column(JSON, nullable=True)
    ai_recommendations = Column(JSON, nullable=True)
    wearables_integration = Column(JSON, nullable=True)
    grocery_list = Column(JSON, nullable=True)
    hydration_tracking = Column(JSON, nullable=True)
    energy_level_correlation = Column(JSON, nullable=True)
    symptoms_tracking = Column(JSON, nullable=True)
    sharing_options = Column(JSON, nullable=True)
    progress_sharing = Column(JSON, nullable=True)
    streaks_and_achievements = Column(JSON, nullable=True)
    daily_goals = Column(JSON, nullable=True)
    graphs_and_charts = Column(JSON, nullable=True)
    weekly_summaries = Column(JSON, nullable=True)
    diet_comparison = Column(JSON, nullable=True)
    multi_language_support = Column(JSON, nullable=True)
    offline_mode = Column(Boolean, nullable=True)


class User(StandardColMixin, Base):

    username = Column(String, nullable=False)
    password_hash = Column(String, nullable=False)
    email = Column(String, nullable=False)
    first_name = Column(String, nullable=False)
    last_name = Column(String, nullable=False)


class NutritionGoal(Base):
    __tablename__ = "nutrition_goal"

    user_id = Column(Integer, ForeignKey("user.id"), primary_key=True)
    calories = Column(Float, nullable=True)
    proteins = Column(Float, nullable=True)
    carbohydrates = Column(Float, nullable=True)
    fats = Column(Float, nullable=True)


class WeightLog(Base):
    __tablename__ = "weight_log"

    user_id = Column(Integer, ForeignKey("user.id"), primary_key=True)
    day = Column(Date, primary_key=True)
    kilograms = Column(Float, nullable=False)


class HealthDailySummary(Base):
    """Minimal daily aggregates imported from a user's phone health store."""

    __tablename__ = "health_daily_summary"
    user_id = Column(Integer, ForeignKey("user.id", ondelete="CASCADE"), primary_key=True)
    platform = Column(String(12), primary_key=True)
    day = Column(Date, primary_key=True)
    steps = Column(Integer, nullable=True)
    active_energy_kcal = Column(Float, nullable=True)
    exercise_minutes = Column(Float, nullable=True)
    weight_kg = Column(Float, nullable=True)
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class HealthWorkout(Base):
    """Workout details imported from a connected device health store."""

    __tablename__ = "health_workout"
    user_id = Column(Integer, ForeignKey("user.id", ondelete="CASCADE"), primary_key=True)
    platform = Column(String(12), primary_key=True)
    workout_id = Column(String(64), primary_key=True)
    activity_type = Column(String(64), nullable=False)
    start_at = Column(DateTime(timezone=True), nullable=False)
    end_at = Column(DateTime(timezone=True), nullable=False)
    duration_seconds = Column(Float, nullable=False)
    active_energy_kcal = Column(Float, nullable=True)
    distance_m = Column(Float, nullable=True)
    source_name = Column(String(128), nullable=True)
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class NutritionEstimateComparison(Base):
    """Per-user record of natural-language estimates compared with USDA."""

    __tablename__ = "nutrition_estimate_comparison"
    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("user.id", ondelete="CASCADE"), nullable=False, index=True)
    food_name = Column(String(300), nullable=False)
    match_percent = Column(Float, nullable=False)
    selected_source = Column(String(80), nullable=False)
    estimate_values = Column(JSON, nullable=False)
    usda_values = Column(JSON, nullable=False)
    selected_values = Column(JSON, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class HealthSyncConnection(Base):
    __tablename__ = "health_sync_connection"
    user_id = Column(Integer, ForeignKey("user.id", ondelete="CASCADE"), primary_key=True)
    platform = Column(String(12), primary_key=True)
    enabled = Column(Boolean, nullable=False, default=True, server_default="true")
    consented_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    last_synced_at = Column(DateTime(timezone=True), nullable=True)


class DiaryActivity(StandardColMixin, Base):
    __table_args__ = (Index("ix_diaryactivity_user_day", "user_id", "day"),)

    user_id = Column(Integer, ForeignKey("user.id"), nullable=False)
    day = Column(Date, nullable=False)
    kind = Column(String(10), nullable=False)
    label = Column(String(100), nullable=False)
    amount = Column(Float, nullable=False)


class SavedMeal(StandardColMixin, Base):
    user_id = Column(Integer, ForeignKey("user.id"), nullable=False, index=True)
    name = Column(String(100), nullable=False)
    items = Column(JSON, nullable=False)
    servings = Column(Integer, nullable=False, default=1)
    instructions = Column(String(4000), nullable=True)


class PlannedMeal(StandardColMixin, Base):
    __table_args__ = (Index("ix_plannedmeal_user_day", "user_id", "day"),)

    user_id = Column(Integer, ForeignKey("user.id"), nullable=False)
    day = Column(Date, nullable=False)
    meal = Column(String(12), nullable=False)
    name = Column(String(100), nullable=False)
    items = Column(JSON, nullable=False)
    servings = Column(Float, nullable=False, default=1)
    logged = Column(Boolean, nullable=False, default=False)


class SavedPlanTemplate(StandardColMixin, Base):
    __tablename__ = "saved_plan_template"

    user_id = Column(Integer, ForeignKey("user.id"), nullable=False, index=True)
    name = Column(String(100), nullable=False)
    items = Column(JSON, nullable=False)


class GroceryCheck(Base):
    __tablename__ = "grocery_check"

    user_id = Column(Integer, ForeignKey("user.id"), primary_key=True)
    week_start = Column(Date, primary_key=True)
    item_key = Column(String(500), primary_key=True)


class FastSession(StandardColMixin, Base):
    user_id = Column(Integer, ForeignKey("user.id"), nullable=False, index=True)
    started_at = Column(DateTime(timezone=True), nullable=False)
    ended_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        Index("ix_fastsession_one_active", "user_id", unique=True, postgresql_where=ended_at.is_(None)),
    )


# # Food Model
# class Food(Base):
#     __tablename__ = "food"

#     id = Column(Integer, primary_key=True, index=True, autoincrement=True)
#     fdc_id = Column(Integer)
#     data_type = Column(String)
#     description = Column(String)
#     food_category_id = Column(String)
#     publication_date = Column(Date)

#     # Relationships
#     # acquisition_samples_as_sample = relationship('AcquisitionSamples', foreign_keys='AcquisitionSamples.fdc_id_of_sample_food', back_populates='sample_food')
#     # acquisition_samples_as_acquisition = relationship('AcquisitionSamples', foreign_keys='AcquisitionSamples.fdc_id_of_acquisition_food', back_populates='acquisition_food')
#     # agricultural_samples = relationship('AgriculturalSamples', back_populates='food')
#     # branded_food = relationship('BrandedFoods', uselist=False, back_populates='food')
#     # food_attributes = relationship('FoodAttribute', back_populates='food')
#     # food_components = relationship('FoodComponent', back_populates='food')
#     # food_nutrients = relationship('FoodNutrient', back_populates='food')
#     # food_calorie_conversion_factors = relationship('FoodCalorieConversionFactor', back_populates='food')
#     # Add other relationships as necessary

# # Food Category Model
# class FoodCategory(Base):
#     __tablename__ = "food_category"

#     id = Column(Integer, primary_key=True)
#     code = Column(String)
#     description = Column(String)

# # Acquisition Samples Model
# class AcquisitionSamples(Base):
#     __tablename__ = "acquisition_samples"

#     fdc_id_of_sample_food = Column(Integer, primary_key=True)
#     fdc_id_of_acquisition_food = Column(Integer)

#     # Relationships
#     # sample_food = relationship('Food', foreign_keys=[fdc_id_of_sample_food], back_populates='acquisition_samples_as_sample')
#     # acquisition_food = relationship('Food', foreign_keys=[fdc_id_of_acquisition_food], back_populates='acquisition_samples_as_acquisition')

# # Agricultural Samples Model
# class AgriculturalSamples(Base):
#     __tablename__ = "agricultural_samples"

#     fdc_id = Column(Integer, primary_key=True)
#     acquisition_date = Column(Date)
#     market_class = Column(String)
#     treatment = Column(String)
#     state = Column(String)

#     # Relationships
#     food = relationship('Food', back_populates='agricultural_samples')

# # Branded Food Model
# class BrandedFoods(Base):
#     __tablename__ = "branded_foods"

#     fdc_id = Column(Integer, primary_key=True)
#     brand_owner = Column(String)
#     brand_name = Column(String)
#     subbrand_name = Column(String)
#     gtin_upc = Column(String)
#     ingredients = Column(String)
#     serving_size = Column(Float)
#     serving_size_unit = Column(String)
#     household_serving_fulltext = Column(String)
#     branded_food_category = Column(String)
#     data_source = Column(String)
#     package_weight = Column(Float)
#     modified_date = Column(Date)
#     available_date = Column(Date)
#     market_country = Column(String)
#     discontinued_date = Column(Date)
#     preparation_state_code = Column(String)
#     trade_channel = Column(String)
#     short_description = Column(String)

#     # Relationships
#     # food = relationship('Food', back_populates='branded_food')

# # Food Attribute Model
# class FoodAttribute(Base):
#     __tablename__ = "food_attribute"

#     id = Column(Integer, primary_key=True)
#     fdc_id = Column(Integer)
#     seq_num = Column(Float)
#     food_attribute_type_id = Column(Integer, ForeignKey('food_attribute_type.id'))
#     name = Column(String)
#     value = Column(String)

#     # Relationships
#     # food = relationship('Food', back_populates='food_attributes')
#     # food_attribute_type = relationship('FoodAttributeType', back_populates='food_attributes')

# class InputFood(Base):
#     __tablename__ = "input_food"

#     id = Column(Integer, primary_key=True)
#     fdc_id = Column(Integer)
#     fdc_id_of_input_food = Column(Integer)
#     seq_num = Column(Integer)
#     amount = Column(Float)
#     sr_code = Column(Integer, ForeignKey('sr_legacy_food.NDB_number'), nullable=True)
#     sr_description = Column(String)
#     unit = Column(String)
#     portion_code = Column(Integer)
#     portion_description = Column(String)
#     gram_weight = Column(Float)
#     retention_code = Column(Integer, ForeignKey('retention_factor.code'), nullable=True)

#     # Relationships
#     # parent_food = relationship('Food', foreign_keys=[fdc_id], back_populates='input_foods')
#     # component_food = relationship('Food', foreign_keys=[fdc_id_of_input_food], back_populates='input_food_components')
#     # sr_legacy_food = relationship('SRLegacyFood', foreign_keys=[sr_code], back_populates='input_foods')
#     # retention_factor = relationship('RetentionFactor', foreign_keys=[retention_code], back_populates='input_foods')


# # Food Attribute Type Model
# class FoodAttributeType(Base):
#     __tablename__ = "food_attribute_type"

#     id = Column(Integer, primary_key=True)
#     name = Column(String)
#     description = Column(String)

#     # Relationships
#     food_attributes = relationship('FoodAttribute', back_populates='food_attribute_type')

# # Food Calorie Conversion Factor Model
# class FoodCalorieConversionFactor(Base):
#     __tablename__ = "food_calorie_conversion_factor"

#     id = Column(Integer, primary_key=True)
#     fdc_id = Column(Integer)
#     protein_value = Column(Float)
#     fat_value = Column(Float)
#     carbohydrate_value = Column(Float)

#     # Relationships
#     food = relationship('Food', back_populates='food_calorie_conversion_factors')

# # Food Component Model
# class FoodComponent(Base):
#     __tablename__ = "food_component"

#     id = Column(Integer, primary_key=True)
#     fdc_id = Column(Integer)
#     name = Column(String)
#     pct_weight = Column(Float)
#     is_refuse = Column(String)
#     gram_weight = Column(Float)
#     data_points = Column(Integer)
#     min_year_acquired = Column(Float)

#     # Relationships
#     food = relationship('Food', back_populates='food_components')

# # Food Nutrient Model
# class FoodNutrient(Base):
#     __tablename__ = "food_nutrient"

#     id = Column(Integer, primary_key=True)
#     fdc_id = Column(Integer)
#     nutrient_id = Column(Integer, ForeignKey('nutrient.id'))
#     amount = Column(Float)
#     data_points = Column(Float)
#     derivation_id = Column(String, ForeignKey('fndds_derivation.derivation_code'))
#     min = Column(Float)
#     max = Column(Float)
#     median = Column(Float)
#     loq = Column(Float)
#     footnote = Column(String)
#     min_year_acquired = Column(Float)
#     percent_daily_value = Column(Float)

#     # Relationships
#     food = relationship('Food', back_populates='food_nutrients')
#     nutrient = relationship('Nutrient', back_populates='food_nutrients')
#     derivation = relationship('FnddsDerivation', back_populates='food_nutrients')

# # Nutrient Model
# class Nutrient(Base):
#     __tablename__ = "nutrient"

#     id = Column(Integer, primary_key=True)
#     name = Column(String)
#     unit_name = Column(String)
#     nutrient_nbr = Column(Float)
#     rank = Column(Float)

#     # Relationships
#     food_nutrients = relationship('FoodNutrient', back_populates='nutrient')
#     lab_method_nutrients = relationship('LabMethodNutrient', back_populates='nutrient')

# # Fndds Derivation Model
# class FnddsDerivation(Base):
#     __tablename__ = "fndds_derivation"

#     derivation_code = Column(String, primary_key=True)
#     derivation_description = Column(String)

#     # Relationships
#     food_nutrients = relationship('FoodNutrient', back_populates='derivation')
#     lab_method_nutrients = relationship('LabMethodNutrient', back_populates='derivation')

# # Lab Method Model
# class LabMethod(Base):
#     __tablename__ = "lab_method"

#     id = Column(Integer, primary_key=True)
#     description = Column(String)
#     technique = Column(String)

#     # Relationships
#     lab_method_nutrients = relationship('LabMethodNutrient', back_populates='lab_method')
#     lab_method_codes = relationship('LabMethodCode', back_populates='lab_method')

# # Lab Method Code Model
# class LabMethodCode(Base):
#     __tablename__ = "lab_method_code"

#     id = Column(Integer, primary_key=True)
#     lab_method_id = Column(Integer, ForeignKey('lab_method.id'))
#     code = Column(String)

#     # Relationships
#     lab_method = relationship('LabMethod', back_populates='lab_method_codes')

# # Lab Method Nutrient Model
# class LabMethodNutrient(Base):
#     __tablename__ = "lab_method_nutrient"

#     id = Column(Integer, primary_key=True)
#     lab_method_id = Column(Integer, ForeignKey('lab_method.id'))
#     nutrient_id = Column(Integer, ForeignKey('nutrient.id'))
#     derivation_id = Column(String, ForeignKey('fndds_derivation.derivation_code'))

#     # Relationships
#     lab_method = relationship('LabMethod', back_populates='lab_method_nutrients')
#     nutrient = relationship('Nutrient', back_populates='lab_method_nutrients')
#     derivation = relationship('FnddsDerivation', back_populates='lab_method_nutrients')

# # Market Acquisition Model
# class MarketAcquisition(Base):
#     __tablename__ = "market_acquisition"

#     fdc_id = Column(Integer, primary_key=True)
#     brand_description = Column(String)
#     expiration_date = Column(Date)
#     label_weight = Column(Float)
#     location = Column(String)
#     acquisition_date = Column(Date)
#     sales_type = Column(String)
#     sample_lot_nbr = Column(String)
#     sell_by_date = Column(Date)
#     store_city = Column(String)
#     store_name = Column(String)
#     store_state = Column(String)
#     upc_code = Column(String)

#     # Relationships
#     food = relationship('Food', back_populates='market_acquisition')

# # Food Model (update to include market acquisition relationship)
# Food.market_acquisition = relationship('MarketAcquisition', uselist=False, back_populates='food')

# # Measure Unit Model
# class MeasureUnit(Base):
#     __tablename__ = "measure_unit"

#     id = Column(Integer, primary_key=True)
#     name = Column(String)

#     # Relationships
#     # Define relationships if any (not specified in initial code)

# # Microbe Model
# class Microbe(Base):
#     __tablename__ = "microbe"

#     id = Column(Integer, primary_key=True)
#     food_id = Column(Integer)
#     method = Column(String)
#     microbe_code = Column(String)
#     min_value = Column(Integer)
#     max_value = Column(Float)
#     uom = Column(String)

#     # Relationships
#     food = relationship('Food', back_populates='microbes')

# # Food Model (update to include microbes relationship)
# Food.microbes = relationship('Microbe', back_populates='food')

# # Retention Factor Model
# class RetentionFactor(Base):
#     __tablename__ = "retention_factor"

#     code = Column(Integer, primary_key=True)  # Set as primary key
#     gid = Column(Integer)
#     food_group_id = Column(Integer)
#     description = Column(String)

#     # Relationships
#     input_foods = relationship('InputFood', back_populates='retention_factor')

# # Sample Food Model
# class SampleFood(Base):
#     __tablename__ = "sample_food"

#     fdc_id = Column(Integer, primary_key=True)

#     # Relationships
#     food = relationship('Food', back_populates='sample_food')

# # Food Model (update to include sample food relationship)
# Food.sample_food = relationship('SampleFood', uselist=False, back_populates='food')

# # SR Legacy Food Model
# class SRLegacyFood(Base):
#     __tablename__ = "sr_legacy_food"

#     fdc_id = Column(Integer, primary_key=True)
#     NDB_number = Column(Integer, unique=True)  # Add unique constraint

#     # Relationships
#     food = relationship('Food', back_populates='sr_legacy_food')
#     input_foods = relationship('InputFood', foreign_keys='InputFood.sr_code', back_populates='sr_legacy_food')


# # Food Model (update to include SR Legacy Food relationship)
# Food.sr_legacy_food = relationship('SRLegacyFood', uselist=False, back_populates='food')

# # Sub-Sample Food Model
# class SubSampleFood(Base):
#     __tablename__ = "sub_sample_food"

#     fdc_id = Column(Integer, primary_key=True)
#     fdc_id_of_sample_food = Column(Integer)

#     # Relationships
#     food = relationship('Food', foreign_keys=[fdc_id], back_populates='sub_sample_foods')
#     sample_food = relationship('Food', foreign_keys=[fdc_id_of_sample_food])

# # Food Model (update to include sub-sample food relationship)
# Food.sub_sample_foods = relationship('SubSampleFood', foreign_keys='SubSampleFood.fdc_id', back_populates='food')

# # Sub-Sample Result Model
# class SubSampleResult(Base):
#     __tablename__ = "sub_sample_result"

#     id = Column(Integer, primary_key=True)
#     food_nutrient_id = Column(Integer, ForeignKey('food_nutrient.id'))
#     adjusted_amount = Column(Float)
#     lab_method_id = Column(Integer, ForeignKey('lab_method.id'))
#     nutrient_name = Column(String)

#     # Relationships
#     food_nutrient = relationship('FoodNutrient', back_populates='sub_sample_results')
#     lab_method = relationship('LabMethod', back_populates='sub_sample_results')

# # Food Nutrient Model (update to include sub-sample results)
# FoodNutrient.sub_sample_results = relationship('SubSampleResult', back_populates='food_nutrient')

# # Lab Method Model (update to include sub-sample results)
# LabMethod.sub_sample_results = relationship('SubSampleResult', back_populates='lab_method')

# # Survey FNDDS Food Model
# class SurveyFnddsFood(Base):
#     __tablename__ = "survey_fndds_food"

#     fdc_id = Column(Integer, primary_key=True)
#     food_code = Column(Integer)
#     wweia_category_code = Column(Integer, ForeignKey('wweia_food_category.wweia_food_category'))
#     start_date = Column(Date)
#     end_date = Column(Date)

#     # Relationships
#     food = relationship('Food', back_populates='survey_fndds_food')
#     wweia_food_category = relationship('WWEIAFoodCategory', back_populates='survey_fndds_foods')

# # Food Model (update to include survey FNDDS food relationship)
# Food.survey_fndds_food = relationship('SurveyFnddsFood', uselist=False, back_populates='food')

# # WWEIA Food Category Model
# class WWEIAFoodCategory(Base):
#     __tablename__ = "wweia_food_category"

#     wweia_food_category = Column(Integer, primary_key=True)
#     wweia_food_category_description = Column(String)

#     # Relationships
#     survey_fndds_foods = relationship('SurveyFnddsFood', back_populates='wweia_food_category')

# # Complete any additional relationships as necessary for other models.

# # Note: For classes like MeasureUnit, RetentionFactor, and others where relationships were not specified, add relationships based on the actual database schema and requirements.

# models.py
from typing import Optional
from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, ARRAY
from sqlalchemy.orm import Mapped, mapped_column, relationship


class Product(Base):
    __tablename__ = "products"

    # Identifiers
    code: Mapped[str] = mapped_column(String, primary_key=True)  # "0037578800800"
    id: Mapped[Optional[String]] = mapped_column(String, nullable=True)

    # Core metadata
    product_name: Mapped[Optional[str]] = mapped_column(Text)
    brands: Mapped[Optional[str]] = mapped_column(Text)
    quantity: Mapped[Optional[str]] = mapped_column(Text)
    countries: Mapped[Optional[str]] = mapped_column(Text)
    lang: Mapped[Optional[str]] = mapped_column(String(8))
    lc: Mapped[Optional[str]] = mapped_column(String(8))
    created_t: Mapped[Optional[int]] = mapped_column(BigInteger)
    last_modified_t: Mapped[Optional[int]] = mapped_column(BigInteger)
    last_updated_t: Mapped[Optional[int]] = mapped_column(BigInteger)
    rev: Mapped[Optional[int]] = mapped_column(Integer)
    complete: Mapped[Optional[int]] = mapped_column(Integer)
    completeness: Mapped[Optional[Float]] = mapped_column(Float)

    # Nutrition / scoring (JSONB blobs)
    nutriments: Mapped[Optional[dict]] = mapped_column(JSONB)
    nutrient_levels: Mapped[Optional[dict]] = mapped_column(JSONB)
    nutriscore: Mapped[Optional[dict]] = mapped_column(JSONB)
    nutriscore_grade: Mapped[Optional[str]] = mapped_column(String(4))
    nutriscore_score: Mapped[Optional[int]] = mapped_column(Integer)

    ecoscore_data: Mapped[Optional[dict]] = mapped_column(JSONB)
    ecoscore_grade: Mapped[Optional[str]] = mapped_column(String(4))
    ecoscore_score: Mapped[Optional[int]] = mapped_column(Integer)

    # Ingredients
    ingredients_text: Mapped[Optional[Text]] = mapped_column(Text)
    ingredients_text_en: Mapped[Optional[Text]] = mapped_column(Text)
    allergens: Mapped[Optional[str]] = mapped_column(Text)
    traces: Mapped[Optional[str]] = mapped_column(Text)

    # Images (flat URLs)
    image_url: Mapped[Optional[str]] = mapped_column(Text)
    image_small_url: Mapped[Optional[str]] = mapped_column(Text)
    image_thumb_url: Mapped[Optional[str]] = mapped_column(Text)
    image_front_url: Mapped[Optional[str]] = mapped_column(Text)
    image_ingredients_url: Mapped[Optional[str]] = mapped_column(Text)
    image_nutrition_url: Mapped[Optional[str]] = mapped_column(Text)

    # Big flexible blobs
    selected_images: Mapped[Optional[dict]] = mapped_column(JSONB)
    images_raw: Mapped[Optional[dict]] = mapped_column(JSONB)  # entire "images" map
    categories_properties: Mapped[Optional[dict]] = mapped_column(JSONB)
    category_properties: Mapped[Optional[dict]] = mapped_column(JSONB)
    ecoscore_other: Mapped[Optional[dict]] = mapped_column(JSONB)

    # Tags (ARRAY or JSONB)
    categories_tags: Mapped[Optional[list[str]]] = mapped_column(ARRAY(Text))
    countries_tags: Mapped[Optional[list[str]]] = mapped_column(ARRAY(Text))
    brands_tags: Mapped[Optional[list[str]]] = mapped_column(ARRAY(Text))
    editors_tags: Mapped[Optional[list[str]]] = mapped_column(ARRAY(Text))
    data_sources_tags: Mapped[Optional[list[str]]] = mapped_column(ARRAY(Text))
    misc_tags: Mapped[Optional[list[str]]] = mapped_column(ARRAY(Text))
    popularity_tags: Mapped[Optional[list[str]]] = mapped_column(ARRAY(Text))
    states_tags: Mapped[Optional[list[str]]] = mapped_column(ARRAY(Text))
    packaging_tags: Mapped[Optional[list[str]]] = mapped_column(ARRAY(Text))
    packaging_materials_tags: Mapped[Optional[list[str]]] = mapped_column(ARRAY(Text))
    packaging_shapes_tags: Mapped[Optional[list[str]]] = mapped_column(ARRAY(Text))
    allergens_tags: Mapped[Optional[list[str]]] = mapped_column(ARRAY(Text))
    traces_tags: Mapped[Optional[list[str]]] = mapped_column(ARRAY(Text))

    # Everything else (future-proof)
    extra_blob: Mapped[dict] = mapped_column(JSONB, default=dict)

    # Relationships
    ingredients: Mapped[list[ProductIngredient]] = relationship(
        back_populates="product", cascade="all, delete-orphan"
    )
    packagings: Mapped[list[ProductPackaging]] = relationship(
        back_populates="product", cascade="all, delete-orphan"
    )
    image_entries: Mapped[list[ProductImage]] = relationship(
        back_populates="product", cascade="all, delete-orphan"
    )


class ProductIngredient(Base):
    __tablename__ = "product_ingredients"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    product_code: Mapped[str] = mapped_column(
        ForeignKey("products.code", ondelete="CASCADE"), index=True
    )

    # Core fields
    ingredient_id: Mapped[Optional[str]] = mapped_column(Text)
    text: Mapped[Optional[str]] = mapped_column(Text)
    rank: Mapped[Optional[int]] = mapped_column(Integer)
    percent_estimate: Mapped[Optional[float]] = mapped_column(Float)
    percent_min: Mapped[Optional[str]] = mapped_column(Text)
    percent_max: Mapped[Optional[str]] = mapped_column(Text)
    processing: Mapped[Optional[str]] = mapped_column(Text)
    vegan: Mapped[Optional[str]] = mapped_column(String(16))
    vegetarian: Mapped[Optional[str]] = mapped_column(String(16))
    ciqual_food_code: Mapped[Optional[str]] = mapped_column(String(32))
    ciqual_proxy_food_code: Mapped[Optional[str]] = mapped_column(String(32))
    ecobalyse_code: Mapped[Optional[str]] = mapped_column(String(64))
    from_palm_oil: Mapped[Optional[str]] = mapped_column(String(8))
    is_in_taxonomy: Mapped[Optional[int]] = mapped_column(Integer)

    extra_blob: Mapped[dict] = mapped_column(JSONB, default=dict)

    product: Mapped[Product] = relationship(back_populates="ingredients")


class ProductPackaging(Base):
    __tablename__ = "product_packagings"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    product_code: Mapped[str] = mapped_column(
        ForeignKey("products.code", ondelete="CASCADE"), index=True
    )

    material: Mapped[Optional[str]] = mapped_column(String(64))
    shape: Mapped[Optional[str]] = mapped_column(String(64))
    food_contact: Mapped[Optional[int]] = mapped_column(Integer)
    environmental_score_material_score: Mapped[Optional[float]] = mapped_column(Float)
    environmental_score_shape_ratio: Mapped[Optional[float]] = mapped_column(Float)
    non_recyclable_and_non_biodegradable: Mapped[Optional[str]] = mapped_column(
        String(32)
    )

    extra_blob: Mapped[dict] = mapped_column(JSONB, default=dict)

    product: Mapped[Product] = relationship(back_populates="packagings")


class ProductImage(Base):
    __tablename__ = "product_images"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    product_code: Mapped[str] = mapped_column(
        ForeignKey("products.code", ondelete="CASCADE"), index=True
    )

    key: Mapped[str] = mapped_column(
        String(64)
    )  # e.g., "1", "front_en", "ingredients_en"
    img_meta: Mapped[dict] = mapped_column(JSONB)  # whole entry (sizes, rev, etc.)
    uploader: Mapped[Optional[str]] = mapped_column(Text)
    uploaded_t: Mapped[Optional[int]] = mapped_column(BigInteger)

    __table_args__ = (
        UniqueConstraint("product_code", "key", name="uq_product_images_product_key"),
    )

    product: Mapped[Product] = relationship(back_populates="image_entries")
