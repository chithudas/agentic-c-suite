from agentic_os import Agent, Agents, Task


def get_weather(city: str) -> str:
    """Get the weather for a city.

    Args:
        city: City name.
    """
    return f"22°C and sunny in {city}"  # stub


# Single agent with a custom tool
Agent(instructions="You are a concise travel assistant.", tools=[get_weather]).start(
    "Should I pack an umbrella for Paris?")

# Two-agent team
researcher = Agent(name="Researcher", role="analyst", goal="Research the topic", tools=["web_search"])
writer = Agent(name="Writer", role="writer", goal="Write a short summary")
t1 = Task("Find 3 recent facts about solid-state batteries", "bullet list", agent=researcher)
t2 = Task("Write a 100-word summary", "one paragraph", agent=writer, context=[t1])
print(Agents([researcher, writer], [t1, t2]).start())
# process="hierarchical" adds a manager that delegates to each agent as a tool.
