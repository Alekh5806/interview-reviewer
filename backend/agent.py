import requests
import json
import re
import time

class InterviewAgent:

    # Models approved for text generation
    PREFERRED_TEXT_MODELS = [
        "gemini-3.8-flash",
        "gemini-3.5-flash-lite",
        "gemini-3.1-flash-lite"
    ]

    def __init__(self, api_key):
        self.api_key = api_key
        self.base_url = "https://generativelanguage.googleapis.com/v1beta"
        
        # CACHE: We will store the working model name here after finding it once.
        self.working_model = None 
        
        # Fallback Questions (The safety net)
        self.fallback_questions = [
            {"question": "Tell me about a challenging project you worked on.", "answer": "Look for STAR method.", "type": "theory"},
            {"question": "How do you approach debugging a complex issue?", "answer": "Isolate variables, check logs.", "type": "coding"},
            {"question": "Explain a technical concept to a non-technical person.", "answer": "Use analogies.", "type": "theory"},
            {"question": "Why is Version Control (Git) important?", "answer": "Collaboration and history.", "type": "theory"},
            {"question": "How do you prioritize tasks under pressure?", "answer": "Impact vs Urgency.", "type": "theory"},
            {"question": "Difference between TCP and UDP?", "answer": "Reliability vs Speed.", "type": "theory"},
            {"question": "Explain Object-Oriented Programming (OOP).", "answer": "Classes, Objects, Inheritance.", "type": "theory"},
            {"question": "How do you ensure code quality?", "answer": "Testing, Reviews.", "type": "theory"},
            {"question": "What is the SDLC?", "answer": "Software Development Life Cycle.", "type": "theory"},
            {"question": "What tech trend excites you?", "answer": "AI, Cloud, etc.", "type": "theory"}
        ]


    def _discover_model(self):
        """
        Discovers an available text-generation model.

        Only explicitly approved text models are selected.
        Specialized TTS and audio models are never used.
        """

        if self.working_model:
            return self.working_model

        print("AGENT: Detecting available text-generation models...")

        url = f"{self.base_url}/models"

        try:
            response = requests.get(
                url,
                params={"key": self.api_key},
                timeout=10
            )

            if response.status_code != 200:
                print(
                    f"AGENT: Model discovery failed "
                    f"with HTTP {response.status_code}."
                )
                return None

            data = response.json()
            models = data.get("models", [])

            available_models = {}

            # Inspect the available model list
            for model in models:

                model_name = model.get("name", "")

                model_id = model_name.removeprefix("models/")

                supported_methods = model.get(
                    "supportedGenerationMethods",
                    []
                )

                # Accept only explicitly approved models
                if (
                    model_id in self.PREFERRED_TEXT_MODELS
                    and "generateContent" in supported_methods
                ):

                    available_models[model_id] = model

            # Select according to our preferred priority
            for preferred_model in self.PREFERRED_TEXT_MODELS:

                if preferred_model in available_models:

                    self.working_model = preferred_model

                    print(
                        "AGENT: Selected Text Model -> "
                        f"{self.working_model}"
                    )

                    return self.working_model

            print(
                "AGENT: No approved text-generation model "
                "was found in the available model list."
            )

        except requests.RequestException:

            print(
                "AGENT: Model discovery network error."
            )

        except (ValueError, TypeError):

            print(
                "AGENT: Invalid model discovery response."
            )

        return None



    def _call_llm(self, prompt):
        # 1. Get the correct model name (Auto-detected)
        model_name = self._discover_model()
        
        # 2. If detection failed, return None immediately (Trigger Fallback)
        if not model_name:
            print("⚠️ AGENT: No model found. Skipping to fallback.")
            return None

        url = f"{self.base_url}/models/{model_name}:generateContent?key={self.api_key}"
        headers = {'Content-Type': 'application/json'}
        
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": 0.7,
                "responseMimeType": "application/json" # Try to force JSON
            }
        }
        
        try:
            response = requests.post(url, headers=headers, json=payload, timeout=20)
            
            if response.status_code == 200:
                return response.json()['candidates'][0]['content']['parts'][0]['text']
            elif response.status_code == 429:
                print("⏳ AGENT: Rate Limit (429). Using Fallback.")
                return None
            else:
                print(f"AGENT: Generation failed with HTTP {response.status_code}.")
                return None
                
        except Exception:
            print("AGENT: Could not complete the generation request.")
            return None

    def generate_interview(self, skills, persona="Formal"):
        target_skills = skills if (skills and len(skills) > 0) else ["Technical Logic"]
        print(f"🤖 AGENT: Generating questions for {target_skills}...")

        prompt = f"""
        Act as a {persona} Interviewer.
        Candidate Skills: {', '.join(target_skills)}.
        
        TASK: Generate exactly 10 interview questions.
        RULES: Mix 4 Logic + 6 Theory questions. Keep them SHORT.
        
        OUTPUT SCHEMA (JSON Only):
        [ {{"question": "text", "answer": "text", "type": "theory"}} ]
        """
        
        raw_text = self._call_llm(prompt)
        
        # Try to parse the AI response
        if raw_text:
            try:
                # Clean up markdown if present
                clean_text = raw_text.replace("```json", "").replace("```", "").strip()
                data = json.loads(clean_text)
                if isinstance(data, list) and len(data) >= 5: return data
                if isinstance(data, dict) and 'questions' in data: return data['questions']
            except: 
                pass
        
        # If ANYTHING went wrong (404, 429, bad JSON), return Fallback
        print("⚠️ AGENT: Using Fallback Questions (Safe Mode).")
        return self.fallback_questions


    def parse_resume(self, text_content):
        """
        Extracts technical skills from resume text.

        Gemini is the primary extraction method.
        Keyword matching is used only as a fallback
        for skills explicitly present in the resume.
        """

        if not isinstance(text_content, str) or not text_content.strip():
            return {
                "skills": [],
                "experience_level": None
            }

        print("RESUME AGENT: Analyzing resume...")

        prompt = f"""
        Extract technical skills explicitly mentioned
        in the following resume.

        Do not invent skills.

        Resume:
        {text_content[:2000]}

        Return only valid JSON in this format:

        {{
            "skills": ["Python", "Java", "React"]
        }}
        """

        raw_text = self._call_llm(prompt)

        final_skills = []

        # Process Gemini response
        if raw_text:
            try:
                clean_text = (
                    raw_text
                    .replace("```json", "")
                    .replace("```", "")
                    .strip()
                )

                data = json.loads(clean_text)

                if isinstance(data, dict):
                    candidate_skills = data.get("skills", [])

                    if isinstance(candidate_skills, list):
                        final_skills = [
                            skill.strip()
                            for skill in candidate_skills
                            if isinstance(skill, str) and skill.strip()
                        ]

            except (json.JSONDecodeError, TypeError):
                print("RESUME AGENT: Invalid AI response.")

        # Evidence-based keyword fallback
        keywords = [
            "Python", "Java", "C++", "JavaScript",
            "React", "Node", "SQL", "AWS", "Docker",
            "Git", "Linux", "Machine Learning",
            "TensorFlow", "Pandas", "Verilog",
            "FPGA", "AutoCAD", "SolidWorks"
        ]

        found_keywords = [
            keyword
            for keyword in keywords
            if re.search(rf"(?<!\w){re.escape(keyword)}(?!\w)", text_content, re.IGNORECASE)
        ]

        # Merge extracted and identified skills without duplicates
        existing_skills = {
            skill.casefold()
            for skill in final_skills
        }

        for keyword in found_keywords:
            if keyword.casefold() not in existing_skills:
                final_skills.append(keyword)
                existing_skills.add(keyword.casefold())

        final_skills = final_skills[:10]

        print(f"RESUME AGENT: Extracted skills -> {final_skills}")

        return {
            "skills": final_skills,
            "experience_level": None
        }
