
from core.tasks import (
    create_task,
    mark_task_completed,
    get_pending_tasks
)
from core.storage import save_tasks, load_tasks


def test_create_task():
    task = create_task("Study Python", "Computer", "high")
    assert task["title"] == "Study Python"
    assert task["completed"] is False


def test_create_task_boundary():
    task = create_task("A", "B", "low")
    assert task["title"] == "A"


def test_create_task_bad_input():
    try:
        create_task("", "Computer", "high")
        assert False
    except ValueError:
        assert True


def test_mark_task_completed():
    task = {"title": "Math", "completed": False}
    result = mark_task_completed(task)
    assert result["completed"] is True


def test_mark_task_completed_boundary():
    task = {"title": "Math", "completed": True}
    result = mark_task_completed(task)
    assert result["completed"] is True


def test_mark_task_completed_bad_input():
    try:
        mark_task_completed("not a task")
        assert False
    except ValueError:
        assert True


def test_get_pending_tasks():
    tasks = [
        {"title": "Math", "completed": False},
        {"title": "Python", "completed": True}
    ]
    result = get_pending_tasks(tasks)
    assert len(result) == 1
    assert result[0]["title"] == "Math"


def test_get_pending_tasks_boundary():
    assert get_pending_tasks([]) == []


def test_get_pending_tasks_bad_input():
    try:
        get_pending_tasks("not a list")
        assert False
    except ValueError:
        assert True


def test_save_and_load_tasks():
    tasks = [{
        "title": "Study Python",
        "subject": "Computer",
        "priority": "high",
        "completed": False
    }]
    save_tasks(tasks, "test_tasks.csv")
    result = load_tasks("test_tasks.csv")
    assert result == tasks


def test_load_missing_file():
    result = load_tasks("missing_test_file.csv")
    assert result == []


def test_save_bad_input():
    try:
        save_tasks("not a list", "test_tasks.csv")
        assert False
    except ValueError:
        assert True


if __name__ == "__main__":
    test_create_task()
    test_create_task_boundary()
    test_create_task_bad_input()
    test_mark_task_completed()
    test_mark_task_completed_boundary()
    test_mark_task_completed_bad_input()
    test_get_pending_tasks()
    test_get_pending_tasks_boundary()
    test_get_pending_tasks_bad_input()
    test_save_and_load_tasks()
    test_load_missing_file()
    test_save_bad_input()

    print("All 12 tests passed successfully!")
