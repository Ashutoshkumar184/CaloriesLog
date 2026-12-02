"""CalorieLog: a small, local meal and nutrition tracker."""

import json
import math
import os
import tempfile
from datetime import date, timedelta
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
FOODS_FILE = DATA_DIR / "foods.json"
USER_FILE = DATA_DIR / "user_data.json"
NUTRIENTS = ("calories", "protein_g", "carbs_g", "fat_g")
LABELS = {
    "calories": "Calories (kcal)",
    "protein_g": "Protein (g)",
    "carbs_g": "Carbohydrates (g)",
    "fat_g": "Fat (g)",
}
DEFAULT_TARGETS = {
    "calories": 2000.0,
    "protein_g": 50.0,
    "carbs_g": 275.0,
    "fat_g": 70.0,
}


class CalorieLogError(Exception):
    """An expected data or storage problem the app can explain to the user."""


def read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise
    except json.JSONDecodeError as exc:
        raise CalorieLogError(
            "A data file contains invalid JSON. Restore a valid copy before continuing."
        ) from exc
    except OSError as exc:
        raise CalorieLogError("Could not read a data file: {}".format(exc)) from exc


def valid_number(value, *, allow_zero=True):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    if not math.isfinite(value):
        return False
    return value >= 0 if allow_zero else value > 0


def load_foods():
    try:
        foods = read_json(FOODS_FILE)
    except FileNotFoundError as exc:
        raise CalorieLogError("The built-in food list is missing: {}".format(FOODS_FILE)) from exc
    if not isinstance(foods, list):
        raise CalorieLogError("The built-in food list must be a JSON list.")
    for food in foods:
        if not isinstance(food, dict) or not str(food.get("name", "")).strip():
            raise CalorieLogError("The built-in food list has an invalid entry.")
        if any(not valid_number(food.get(key)) for key in NUTRIENTS):
            raise CalorieLogError("A built-in food has invalid nutrition values.")
    return foods


def load_data():
    if not USER_FILE.exists():
        return {"targets": dict(DEFAULT_TARGETS), "meals": []}
    data = read_json(USER_FILE)
    if not isinstance(data, dict) or not isinstance(data.get("meals"), list):
        raise CalorieLogError("The saved tracker file has an invalid structure.")

    targets = data.get("targets", {})
    if not isinstance(targets, dict):
        raise CalorieLogError("Saved daily targets are invalid.")
    normalized_targets = {}
    for key in NUTRIENTS:
        value = targets.get(key, DEFAULT_TARGETS[key])
        if not valid_number(value, allow_zero=False):
            raise CalorieLogError("A saved daily target is invalid.")
        normalized_targets[key] = float(value)

    for meal in data["meals"]:
        if not isinstance(meal, dict):
            raise CalorieLogError("A saved meal entry is invalid.")
        try:
            date.fromisoformat(meal["date"])
        except (KeyError, TypeError, ValueError) as exc:
            raise CalorieLogError("A saved meal has an invalid date.") from exc
        if not str(meal.get("name", "")).strip():
            raise CalorieLogError("A saved meal is missing its name.")
        if not valid_number(meal.get("servings"), allow_zero=False):
            raise CalorieLogError("A saved meal has an invalid serving count.")
        if any(not valid_number(meal.get(key)) for key in NUTRIENTS):
            raise CalorieLogError("A saved meal has invalid nutrition values.")

    return {"targets": normalized_targets, "meals": data["meals"]}


def save_data(data):
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=str(DATA_DIR), delete=False
        ) as temporary_file:
            json.dump(data, temporary_file, indent=2, ensure_ascii=False)
            temporary_file.write("\n")
            temporary_path = Path(temporary_file.name)
        os.replace(str(temporary_path), str(USER_FILE))
    except OSError as exc:
        if temporary_path is not None:
            try:
                temporary_path.unlink(missing_ok=True)
            except OSError:
                pass
        raise CalorieLogError("Could not save your tracker data: {}".format(exc)) from exc


def prompt_number(prompt, *, allow_zero=True):
    while True:
        raw_value = input(prompt).strip()
        try:
            value = float(raw_value)
        except ValueError:
            print("Enter a number, such as 250 or 12.5.")
            continue
        if not math.isfinite(value) or (value < 0 if allow_zero else value <= 0):
            qualifier = "zero or a positive number" if allow_zero else "a number greater than zero"
            print("Enter {}.".format(qualifier))
            continue
        return value


def prompt_date(prompt="Date [today]: "):
    while True:
        raw_value = input(prompt).strip()
        if not raw_value:
            return date.today()
        try:
            return date.fromisoformat(raw_value)
        except ValueError:
            print("Use the date format YYYY-MM-DD (for example, 2026-11-28).")


def prompt_meal_name():
    while True:
        name = input("Food or meal name: ").strip()
        if name:
            return name
        print("The meal name cannot be blank.")


def choose_food(foods):
    print("\nChoose a food (nutrition is estimated per listed serving):")
    for index, food in enumerate(foods, start=1):
        print("  {}. {} - {} kcal".format(index, food["name"], food["calories"]))
    manual_option = len(foods) + 1
    print("  {}. Enter a food manually".format(manual_option))
    while True:
        choice = input("Selection: ").strip()
        try:
            index = int(choice)
        except ValueError:
            print("Choose one of the listed numbers.")
            continue
        if 1 <= index <= len(foods):
            return dict(foods[index - 1])
        if index == manual_option:
            return {
                "name": prompt_meal_name(),
                "calories": prompt_number("Calories per serving (kcal): "),
                "protein_g": prompt_number("Protein per serving (g): "),
                "carbs_g": prompt_number("Carbohydrates per serving (g): "),
                "fat_g": prompt_number("Fat per serving (g): "),
            }
        print("Choose one of the listed numbers.")


def add_meal(data, foods):
    meal_date = prompt_date("Meal date [today]: ")
    food = choose_food(foods)
    servings = prompt_number("Number of servings: ", allow_zero=False)
    meal = {
        "date": meal_date.isoformat(),
        "name": food["name"],
        "servings": servings,
    }
    for key in NUTRIENTS:
        meal[key] = round(float(food[key]) * servings, 2)
    data["meals"].append(meal)
    save_data(data)
    print("Saved {} serving(s) of {} for {}.".format(servings, food["name"], meal["date"]))


def meals_on(data, selected_date):
    date_text = selected_date.isoformat()
    return [meal for meal in data["meals"] if meal["date"] == date_text]


def totals_for(meals):
    return {
        key: round(sum(float(meal[key]) for meal in meals), 2)
        for key in NUTRIENTS
    }


def format_amount(key, value):
    if key == "calories":
        return "{:.0f} kcal".format(value)
    return "{:.1f} g".format(value)


def print_meal_list(meals):
    if not meals:
        print("No meals recorded for this date.")
        return
    print("\nMeals:")
    for index, meal in enumerate(meals, start=1):
        print(
            "  {}. {} x {} - {} kcal, P {} g, C {} g, F {} g".format(
                index,
                meal["name"],
                meal["servings"],
                format_amount("calories", meal["calories"]).replace(" kcal", ""),
                format_amount("protein_g", meal["protein_g"]).replace(" g", ""),
                format_amount("carbs_g", meal["carbs_g"]).replace(" g", ""),
                format_amount("fat_g", meal["fat_g"]).replace(" g", ""),
            )
        )


def print_target_comparison(totals, targets):
    print("\nDaily totals compared with your targets:")
    for key in NUTRIENTS:
        amount = totals[key]
        target = targets[key]
        percent = amount / target * 100
        if math.isclose(amount, target, rel_tol=0.02):
            status = "near target"
        elif amount < target:
            status = "below target"
        else:
            status = "above target"
        print(
            "  {:22} {:>10} / {:>10} ({:5.1f}%) - {}".format(
                LABELS[key], format_amount(key, amount), format_amount(key, target), percent, status
            )
        )


def show_daily_summary(data):
    selected_date = prompt_date("Summary date [today]: ")
    meals = meals_on(data, selected_date)
    print("\nDaily summary for {}".format(selected_date.isoformat()))
    print_meal_list(meals)
    print_target_comparison(totals_for(meals), data["targets"])


def show_meals(data):
    selected_date = prompt_date("Meal list date [today]: ")
    print("\nMeals recorded for {}".format(selected_date.isoformat()))
    print_meal_list(meals_on(data, selected_date))


def show_weekly_summary(data):
    selected_date = prompt_date("Any date in the week [today]: ")
    week_start = selected_date - timedelta(days=selected_date.weekday())
    week_dates = [week_start + timedelta(days=offset) for offset in range(7)]
    print("\nWeekly summary: {} to {}".format(week_dates[0], week_dates[-1]))
    weekly_meals = []
    logged_days = 0
    print("  Date        Day        Meals   Calories")
    print("  ----------  ---------  -----   --------")
    for current_date in week_dates:
        day_meals = meals_on(data, current_date)
        weekly_meals.extend(day_meals)
        if day_meals:
            logged_days += 1
            calories = totals_for(day_meals)["calories"]
            calories_text = "{:.0f} kcal".format(calories)
        else:
            calories_text = "-"
        print(
            "  {}  {:9}  {:>5}   {:>8}".format(
                current_date.isoformat(), current_date.strftime("%A"), len(day_meals), calories_text
            )
        )

    if not weekly_meals:
        print("\nNo meals were recorded in this week.")
        return
    weekly_totals = totals_for(weekly_meals)
    print("\nWeekly totals:")
    for key in NUTRIENTS:
        print("  {:22} {}".format(LABELS[key], format_amount(key, weekly_totals[key])))
    print("\nAverage per recorded day ({} day(s)) compared with daily targets:".format(logged_days))
    averages = {key: weekly_totals[key] / logged_days for key in NUTRIENTS}
    print_target_comparison(averages, data["targets"])


def update_targets(data):
    print("\nEnter your own daily targets. These example defaults are not medical advice.")
    for key in NUTRIENTS:
        current = data["targets"][key]
        value = prompt_number(
            "{} [{}]: ".format(LABELS[key], format_amount(key, current)), allow_zero=False
        )
        data["targets"][key] = value
    save_data(data)
    print("Daily targets saved.")


def print_menu():
    print("\nCalorieLog - Meal and Nutrition Tracker")
    print("1. Add a meal")
    print("2. Daily summary")
    print("3. Weekly summary")
    print("4. Set daily targets")
    print("5. List meals for a date")
    print("6. Exit")


def main():
    try:
        foods = load_foods()
        data = load_data()
        while True:
            print_menu()
            choice = input("Choose an option: ").strip()
            if choice == "1":
                add_meal(data, foods)
            elif choice == "2":
                show_daily_summary(data)
            elif choice == "3":
                show_weekly_summary(data)
            elif choice == "4":
                update_targets(data)
            elif choice == "5":
                show_meals(data)
            elif choice == "6":
                print("Goodbye. Your meals and targets are saved locally.")
                return
            else:
                print("Choose a number from 1 to 6.")
    except CalorieLogError as exc:
        print("\nCalorieLog could not continue: {}".format(exc))
    except (KeyboardInterrupt, EOFError):
        print("\nCalorieLog closed. Any previously saved data is still available.")


if __name__ == "__main__":
    main()
