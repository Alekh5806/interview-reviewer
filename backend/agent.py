import requests
import json
import time

class InterviewAgent:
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
        """Prioritizes 1.5-Flash (High limits) over 2.5 (Strict limits)."""
        if self.working_model: return self.working_model

        print("🕵️ AGENT: Detecting available models...")
        url = f"{self.base_url}/models?key={self.api_key}"
        
        try:
            response = requests.get(url, timeout=10)
            if response.status_code == 200:
                data = response.json()
                models = data.get('models', [])
                
                # 1. First, try to find the STABLE 1.5 Flash (Best for free tier)
                for m in models:
                    if 'gemini-1.5-flash' in m['name']:
                        self.working_model = m['name'].replace("models/", "")
                        print(f"✅ AGENT: Selected Stable Model -> {self.working_model}")
                        return self.working_model
                
                # 2. If not found, take ANY generative model (like 2.5 or Pro)
                for m in models:
                    if 'generateContent' in m.get('supportedGenerationMethods', []):
                        self.working_model = m['name'].replace("models/", "")
                        print(f"⚠️ AGENT: Defaulting to Newer Model -> {self.working_model}")
                        return self.working_model
            
            print(f"❌ AGENT: Detection failed ({response.status_code})")
        except Exception as e:
            print(f"❌ AGENT: Network error ({e})")
        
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
                print(f"⚠️ AGENT: API Error {response.status_code} - {response.text}")
                return None
                
        except Exception as e:
            print(f"⚠️ AGENT: Connection Error: {e}")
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
        print("📄 AGENT: Scanning resume...")
        prompt = f"""
        Extract technical skills from this resume.
        Resume: {text_content[:2000]}
        Return JSON: {{\"skills\": ["Skill1", "Skill2"]}}
        """
        
        raw_text = self._call_llm(prompt)
        final_skills = []
        
        if raw_text:
            try:
                clean_text = raw_text.replace("```json", "").replace("```", "").strip()
                data = json.loads(clean_text)
                if "skills" in data: final_skills = data["skills"]
            except: pass

        # Keyword Backup (Always reliable)
        keywords = ["Python", "Java", "C++", "JavaScript", "React", "Node", "SQL", "AWS", "Docker", "Git", "Linux", "Machine Learning", "TensorFlow", "Pandas", "Verilog", "FPGA", "AutoCAD", "SolidWorks"]
        found_keywords = [k for k in keywords if k.lower() in text_content.lower()]
        
        if not final_skills: final_skills = found_keywords
        else: final_skills.extend([k for k in found_keywords if k not in final_skills])

        if not final_skills: final_skills = ["General Technical"]
            
        print(f"✅ AGENT: Skills -> {final_skills[:10]}")
        return {"skills": final_skills[:10], "experience_level": "Fresher"}