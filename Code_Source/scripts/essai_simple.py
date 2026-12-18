from dotenv import load_dotenv

load_dotenv()

from backend import llm_service

print(llm_service.answer_general("C'est quoi un cercle ?", "fr", []))
print(llm_service.answer_course("Combien de côtés a un triangle ?", "Un triangle a 3 côtés.", "fr"))
print(llm_service.interpret_intent("mets en pause", {"screen": "reader"}))