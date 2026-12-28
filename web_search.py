
from ddgs import DDGS


def search_web(question, max_results=8):
    try:
        results = DDGS().text(
            question,
            max_results=max_results
        )

        formatted_results = []

        for result in results:
            formatted_results.append({
                "title": result.get("title", ""),
                "description": result.get("body", ""),
                "link": result.get("href", ""),
                "date": ""
            })

        return formatted_results

    except Exception as error:
        print("Web search error:", error)
        return []
