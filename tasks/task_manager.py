
from tasks.database import connect_db


def add_task(title, description="", due_date=""):
    connection = connect_db()
    cursor = connection.cursor()

    cursor.execute(
        """
        INSERT INTO tasks (title, description, due_date)
        VALUES (?, ?, ?)
        """,
        (title, description, due_date)
    )

    connection.commit()
    connection.close()

    return "Task added successfully!"


def get_tasks():
    connection = connect_db()
    cursor = connection.cursor()

    cursor.execute(
        """
        SELECT id, title, description, due_date, status
        FROM tasks
        ORDER BY id DESC
        """
    )

    tasks = cursor.fetchall()
    connection.close()

    return tasks


def delete_task(task_id):
    connection = connect_db()
    cursor = connection.cursor()

    cursor.execute(
        "DELETE FROM tasks WHERE id = ?",
        (task_id,)
    )

    deleted = cursor.rowcount
    connection.commit()
    connection.close()

    if deleted:
        return "Task deleted successfully!"

    return "Task ID not found."


def complete_task(task_id):
    connection = connect_db()
    cursor = connection.cursor()

    cursor.execute(
        "UPDATE tasks SET status = 'Completed' WHERE id = ?",
        (task_id,)
    )

    updated = cursor.rowcount
    connection.commit()
    connection.close()

    if updated:
        return "Task marked as completed!"

    return "Task ID not found."
