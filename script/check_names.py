import inspect, re
import app.llm, app.models, app.rules
src = inspect.getsource(app.rules)
for var, model in (("facts", app.llm.PostingFacts), ("profile", app.models.Profile), ("posting", app.models.Posting)):
    bad = sorted(set(re.findall(rf"\b{var}\.(\w+)", src)) - set(model.model_fields))
    print(f"{var}: {'OK' if not bad else 'unknown fields ' + ', '.join(bad)}")