
from memory.database import connect_db


def save_memory(category, information):
    connection = connect_db()
    cursor = connection.cursor()

    cursor.execute(
        "INSERT INTO memories (category, information) VALUES (?, ?)",
        (category, information)
    )

    connection.commit()
    connection.close()

    return "Memory saved successfully!"


def get_all_memories():
    connection = connect_db()
    cursor = connection.cursor()

    cursor.execute(
        "SELECT id, category, information, created_at FROM memories"
    )

    memories = cursor.fetchall()
    connection.close()

    return memories


def search_memory(keyword):
    connection = connect_db()
    cursor = connection.cursor()

    cursor.execute(
        "SELECT id, category, information FROM memories "
        "WHERE information LIKE ? OR category LIKE ?",
        (f"%{keyword}%", f"%{keyword}%")
    )

    memories = cursor.fetchall()
    connection.close()

    return memories
