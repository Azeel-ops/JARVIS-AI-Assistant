
from google import genai
from config import GEMINI_API_KEY

from memory.database import create_table as create_memory_table
from memory.memory_manager import (
    save_memory,
    get_all_memories,
    search_memory
)

from tasks.database import create_table as create_task_table
from tasks.task_manager import (
    add_task,
    get_tasks,
    delete_task,
    complete_task
)

from web_search import search_web


client = genai.Client(api_key=GEMINI_API_KEY)

create_memory_table()
create_task_table()


print("\n================================")
print("       JARVIS AI ASSISTANT")
print("================================")
print("Hello! I am JARVIS, your personal AI assistant.")

print("\nAvailable commands:")
print("/remember category | information")
print("/memories")
print("/find keyword")
print("/search question")
print("/addtask title | description | YYYY-MM-DD")
print("/tasks")
print("/done task_id")
print("/deletetask task_id")
print("/code programming question")
print("/exit")
print("================================\n")


while True:
    user_message = input("You: ").strip()

    if not user_message:
        continue

    if user_message.lower() == "/exit":
        print("JARVIS: Goodbye!")
        break

    # SAVE MEMORY
    if user_message.startswith("/remember "):
        try:
            details = user_message[len("/remember "):]
            category, information = details.split("|", 1)

            print(save_memory(category.strip(), information.strip()))

        except ValueError:
            print("Use: /remember category | information")

        continue

    # VIEW MEMORIES
    if user_message == "/memories":
        memories = get_all_memories()

        if memories:
            print("\nJARVIS: Your saved memories:")

            for memory in memories:
                print(f"{memory[1]}: {memory[2]}")
        else:
            print("JARVIS: No memories saved yet.")

        continue

    # SEARCH MEMORY
    if user_message.startswith("/find "):
        keyword = user_message[len("/find "):].strip()
        results = search_memory(keyword)

        if results:
            print("\nJARVIS: Matching memories:")

            for memory in results:
                print(f"{memory[1]}: {memory[2]}")
        else:
            print("JARVIS: No matching memories found.")

        continue

    # INTERNET SEARCH
    if user_message.startswith("/search "):
        query = user_message[len("/search "):].strip()

        if not query:
            print("JARVIS: Please enter a search question.")
            continue

        print("\nJARVIS: Searching the internet...")

        results = search_web(query)

        if not results:
            print("JARVIS: No search results found. Please try again.")
            continue

        search_context = "\n".join(
            f"Title: {result['title']}\n"
            f"Link: {result['link']}\n"
            f"Description: {result['description']}"
            for result in results
        )

        prompt = f"""
        You are JARVIS, a personal AI assistant.
        Answer using these internet search results.

        User question:
        {query}

        Search results:
        {search_context}

        Instructions:
        1. Summarize important information.
        2. Use simple language.
        3. Include relevant source links.
        4. Do not invent facts.
        """

    # ADD TASK
    elif user_message.startswith("/addtask "):
        try:
            details = user_message[len("/addtask "):]
            parts = [part.strip() for part in details.split("|")]

            if len(parts) != 3 or not parts[0]:
                print("Use: /addtask title | description | YYYY-MM-DD")
            else:
                print(add_task(parts[0], parts[1], parts[2]))

        except Exception as error:
            print("Task error:", error)

        continue

    # VIEW TASKS
    elif user_message == "/tasks":
        tasks = get_tasks()

        if tasks:
            print("\nJARVIS: Your tasks:")

            for task in tasks:
                print(
                    f"\nID: {task[0]}"
                    f"\nTitle: {task[1]}"
                    f"\nDescription: {task[2]}"
                    f"\nDue date: {task[3]}"
                    f"\nStatus: {task[4]}"
                )
        else:
            print("JARVIS: No tasks found.")

        continue

    # COMPLETE TASK
    elif user_message.startswith("/done "):
        try:
            task_id = int(user_message[len("/done "):].strip())
            print(complete_task(task_id))
        except ValueError:
            print("Use: /done task_id")

        continue

    # DELETE TASK
    elif user_message.startswith("/deletetask "):
        try:
            task_id = int(user_message[len("/deletetask "):].strip())
            print(delete_task(task_id))
        except ValueError:
            print("Use: /deletetask task_id")

        continue

    # AI CODING ASSISTANT
    elif user_message.startswith("/code "):
        coding_question = user_message[len("/code "):].strip()

        if not coding_question:
            print("JARVIS: Please enter a programming question.")
            continue

        prompt = f"""
        You are JARVIS, an expert programming assistant.

        Help the user with this programming request:
        {coding_question}

        Instructions:
        1. Explain in beginner-friendly language.
        2. Generate clean and readable code when requested.
        3. Explain the code step by step.
        4. Help identify and fix programming errors.
        5. Never claim that code has been executed or tested unless it has.
        6. Never execute code automatically.
        """

    # NORMAL AI CHAT
    else:
        memories = get_all_memories()

        memory_context = "\n".join(
            f"{memory[1]}: {memory[2]}"
            for memory in memories
        )

        if not memory_context:
            memory_context = "No personal memories saved yet."

        prompt = f"""
        You are JARVIS, a personal AI assistant.

        Saved information about the user:
        {memory_context}

        Instructions:
        1. Use saved personal information when relevant.
        2. Do not invent personal information.
        3. Answer clearly and helpfully.

        User message:
        {user_message}
        """

    # SEND REQUEST TO GEMINI
    try:
        response = client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=prompt
        )

        print("\nJARVIS:", response.text, "\n")

    except Exception as error:
        print("\nJARVIS: Something went wrong.")
        print("Error:", error, "\n")
