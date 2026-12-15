import csv


def save_tasks(tasks, filename="tasks.csv"):
    """
    Save study tasks to a CSV file.

    Args:
        tasks: A list of task dictionaries.
        filename: The CSV file name.

    Returns:
        True when saving succeeds.
    """
    if not isinstance(tasks, list):
        raise ValueError("Tasks must be a list.")

    with open(filename, "w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(
            file,
            fieldnames=["title", "subject", "priority", "completed"]
        )
        writer.writeheader()
        writer.writerows(tasks)

    return True


def load_tasks(filename="tasks.csv"):
    """
    Load study tasks from a CSV file.

    Args:
        filename: The CSV file name.

    Returns:
        A list of task dictionaries.
    """
    try:
        with open(filename, "r", newline="", encoding="utf-8") as file:
            reader = csv.DictReader(file)
            tasks = []

            for row in reader:
                tasks.append({
                    "title": row["title"],
                    "subject": row["subject"],
                    "priority": row["priority"],
                    "completed": row["completed"].lower() == "true"
                })

            return tasks

    except FileNotFoundError:
        return []