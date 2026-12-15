
from core.tasks import create_task, mark_task_completed, get_pending_tasks
from core.storage import save_tasks, load_tasks


def main():
    """Run the StudyFlow command-line application."""

    tasks = load_tasks()

    while True:
        print("\n===== StudyFlow =====")
        print("1. Add a task")
        print("2. View all tasks")
        print("3. Complete a task")
        print("4. Exit")

        choice = input("Choose an option (1-4): ").strip()

        if choice == "1":
            print("\n--- Add New Task ---")

            title = input("Task title: ")
            subject = input("Subject: ")

            print("Priority:")
            print("1. Low")
            print("2. Medium")
            print("3. High")

            priority_choice = input("Choose priority: ").strip()

            if priority_choice == "1":
                priority = "low"
            elif priority_choice == "2":
                priority = "medium"
            elif priority_choice == "3":
                priority = "high"
            else:
                print("Invalid priority.")
                continue

            try:
                task = create_task(title, subject, priority)
                tasks.append(task)
                save_tasks(tasks)
                print("Task added successfully!")

            except ValueError as error:
                print("Error:", error)

        elif choice == "2":
            print("\n--- All Tasks ---")

            if not tasks:
                print("No tasks found.")
            else:
                for number, task in enumerate(tasks, 1):
                    status = "Completed" if task["completed"] else "Pending"
                    print(
                        f"{number}. {task['title']} - "
                        f"{task['subject']} - {task['priority']} - {status}"
                    )

        elif choice == "3":
            print("\n--- Complete a Task ---")

            if not tasks:
                print("No tasks available.")
                continue

            for number, task in enumerate(tasks, 1):
                status = "Completed" if task["completed"] else "Pending"
                print(f"{number}. {task['title']} - {status}")

            try:
                task_number = int(input("Enter task number: "))

                if 1 <= task_number <= len(tasks):
                    index = task_number - 1
                    tasks[index] = mark_task_completed(tasks[index])
                    save_tasks(tasks)
                    print("Task completed successfully!")
                else:
                    print("Invalid task number.")

            except ValueError:
                print("Please enter a valid number.")

        elif choice == "4":
            print("Thank you for using StudyFlow!")
            break

        else:
            print("Invalid choice. Please choose 1, 2, 3, or 4.")


if __name__ == "__main__":
    main()
