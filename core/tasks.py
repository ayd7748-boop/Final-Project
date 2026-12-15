
def create_task(title, subject, priority):
    """
    Create a study task after validating its information.

    Args:
        title: The task description.
        subject: The school subject.
        priority: The task priority.

    Returns:
        A dictionary containing the task information.
    """
    if not isinstance(title, str) or not title.strip():
        raise ValueError("Task title cannot be empty.")

    if not isinstance(subject, str) or not subject.strip():
        raise ValueError("Subject cannot be empty.")

    if priority not in ("low", "medium", "high"):
        raise ValueError("Priority must be low, medium, or high.")

    return {
        "title": title.strip(),
        "subject": subject.strip(),
        "priority": priority,
        "completed": False
    }


def mark_task_completed(task):
    """
    Mark a task as completed.

    Args:
        task: A dictionary representing a study task.

    Returns:
        The updated task dictionary.
    """
    if not isinstance(task, dict) or "completed" not in task:
        raise ValueError("Invalid task.")

    task["completed"] = True
    return task


def get_pending_tasks(tasks):
    """
    Return all tasks that are not completed.

    Args:
        tasks: A list of task dictionaries.

    Returns:
        A list containing pending tasks.
    """
    if not isinstance(tasks, list):
        raise ValueError("Tasks must be a list.")

    return [task for task in tasks if not task.get("completed", False)]
