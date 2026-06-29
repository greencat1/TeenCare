import pandas as pd
import json
import os
import random
from collections import defaultdict

# ==================== PARSING ====================
def parse_json(x):
    if pd.isna(x) or str(x).strip() == '':
        return []
    try:
        return json.loads(str(x).replace('""', '"'))
    except:
        return []

def parse_slots(data):
    slots = set()
    for item in data:
        if isinstance(item, dict):
            day = str(item.get('day', '')).lower().strip()
            if 'slots' in item and isinstance(item['slots'], list):
                for s in item.get('slots', []):
                    if isinstance(s, dict):
                        slots.add((day, str(s.get('start_time', '')).strip()))
            else:
                slots.add((day, str(item.get('start_time', '')).strip()))
    return slots

# ==================== CONFIG ====================
def load_config():
    default = {
        "max_students_per_mentor": 10,
        "rejection_rate": 0.2,
        "gender_weight": 35,
        "time_weight": 50,
        "text_weight_q2": 15,
        "text_weight_q3": 30,
        "text_weight_q4": 20,
        "text_keywords": ['cảm xúc', 'thói quen', 'tiến độ', 'hỗ trợ', 'kiên nhẫn', 'tự tin'],
        "min_score_threshold": 0,
        "random_seed": 42
    }
    if os.path.exists('config.json'):
        with open('config.json', 'r', encoding='utf-8') as f:
            user = json.load(f)
            default.update(user)
    else:
        with open('config.json', 'w', encoding='utf-8') as f:
            json.dump(default, f, indent=4, ensure_ascii=False)
    return default

def load_overrides():
    default = {"force": [], "block": [], "exclude_students": [], "exclude_mentors": []}
    if os.path.exists('overrides.json'):
        with open('overrides.json', 'r', encoding='utf-8') as f:
            return json.load(f)
    else:
        with open('overrides.json', 'w', encoding='utf-8') as f:
            json.dump(default, f, indent=4, ensure_ascii=False)
        return default

# ==================== MAIN MATCHER ====================
class Matcher:
    def __init__(self):
        self.config = load_config()
        self.overrides = load_overrides()
        self.mentors = pd.read_csv('mentors_prod_200_enriched.csv')
        self.students = pd.read_csv('students_prod_2000_enriched.csv')
        self.mentors['slots'] = self.mentors['capacity'].apply(parse_json).apply(parse_slots)
        self.students['slots'] = self.students['learning_slot'].apply(parse_json).apply(parse_slots)
        self.mentors_dict = {m['ID']: m for _, m in self.mentors.iterrows()}
        self.students_dict = {s['ID']: s for _, s in self.students.iterrows()}
        
    def score(self, mentor, student, text_weight):
        """Calculate match score with configurable weights"""
        # Hard constraints
        if mentor['gender'] != student['gender']:
            return -999
        
        if not (mentor['slots'] & student['slots']):
            return -999
        
        # Base score
        score = self.config['gender_weight'] + self.config['time_weight']
        
        # Text matching (soft)
        if text_weight > 0:
            m_text = str(mentor.get('expectation', '') + ' ' + mentor.get('personalites', '')).lower()
            s_text = str(student.get('expectation', '') + ' ' + student.get('symptom', '')).lower()
            matches = sum(1 for kw in self.config['text_keywords'] if kw in m_text and kw in s_text)
            score += (matches / max(1, len(self.config['text_keywords']))) * text_weight
        
        return score
    
    def assign(self, students_df, text_weight):
        """Assign students to mentors"""
        load = defaultdict(int)
        max_load = self.config['max_students_per_mentor']
        results = []
        unassigned = []
        min_score = self.config['min_score_threshold']
        
        students_sorted = students_df.copy()
        students_sorted['n_slots'] = students_sorted['slots'].apply(len)
        students_sorted = students_sorted.sort_values(['n_slots', 'ID'])
        
        mentors_list = self.mentors.to_dict('records')
        
        for _, student in students_sorted.iterrows():
            sid = student['ID']
            
            if sid in self.overrides.get('exclude_students', []):
                continue
            
            forced = None
            for f in self.overrides.get('force', []):
                if f.get('student_id') == sid:
                    forced = f.get('mentor_id')
                    break
            
            best_score = -1
            best_mentor = None
            
            candidates = []
            for m in mentors_list:
                if m['ID'] in self.overrides.get('exclude_mentors', []):
                    continue
                if load.get(m['ID'], 0) >= max_load:
                    continue
                if any(b.get('student_id') == sid and b.get('mentor_id') == m['ID'] for b in self.overrides.get('block', [])):
                    continue
                
                sc = self.score(m, student, text_weight)
                if sc >= min_score:
                    candidates.append((sc, m))
            
            if forced:
                for sc, m in candidates:
                    if m['ID'] == forced:
                        best_score = sc
                        best_mentor = m
                        break
                
                if best_mentor is None:
                    for sc, m in candidates:
                        if sc > best_score:
                            best_score = sc
                            best_mentor = m
            else:
                for sc, m in candidates:
                    if sc > best_score:
                        best_score = sc
                        best_mentor = m
            
            if best_mentor and best_score >= min_score:
                results.append({
                    'student_id': sid,
                    'student_name': student['Name'],
                    'mentor_id': best_mentor['ID'],
                    'mentor_name': best_mentor['Name'],
                    'score': best_score
                })
                load[best_mentor['ID']] += 1
            else:
                unassigned.append(sid)
        
        return pd.DataFrame(results), load, unassigned
    
    def assign_rejected(self, students_df, text_weight, existing_load):
        """Assign only rejected students"""
        max_load = self.config['max_students_per_mentor']
        results = []
        unassigned = []
        load = existing_load.copy()
        min_score = self.config['min_score_threshold']
        
        mentors_list = self.mentors.to_dict('records')
        
        for _, student in students_df.iterrows():
            sid = student['ID']
            
            if sid in self.overrides.get('exclude_students', []):
                continue
            
            forced = None
            for f in self.overrides.get('force', []):
                if f.get('student_id') == sid:
                    forced = f.get('mentor_id')
                    break
            
            best_score = -1
            best_mentor = None
            
            candidates = []
            for m in mentors_list:
                if m['ID'] in self.overrides.get('exclude_mentors', []):
                    continue
                if load.get(m['ID'], 0) >= max_load:
                    continue
                if any(b.get('student_id') == sid and b.get('mentor_id') == m['ID'] for b in self.overrides.get('block', [])):
                    continue
                
                sc = self.score(m, student, text_weight)
                if sc >= min_score:
                    candidates.append((sc, m))
            
            if forced:
                for sc, m in candidates:
                    if m['ID'] == forced:
                        best_score = sc
                        best_mentor = m
                        break
                
                if best_mentor is None:
                    for sc, m in candidates:
                        if sc > best_score:
                            best_score = sc
                            best_mentor = m
            else:
                for sc, m in candidates:
                    if sc > best_score:
                        best_score = sc
                        best_mentor = m
            
            if best_mentor and best_score >= min_score:
                results.append({
                    'student_id': sid,
                    'student_name': student['Name'],
                    'mentor_id': best_mentor['ID'],
                    'mentor_name': best_mentor['Name'],
                    'score': best_score
                })
                load[best_mentor['ID']] += 1
            else:
                unassigned.append(sid)
        
        return pd.DataFrame(results), load, unassigned
    
    def run(self):
        print("\n" + "="*70)
        print("MENTOR-STUDENT MATCHING TOOL")
        print("="*70)
        print(f"Students: {len(self.students)} | Mentors: {len(self.mentors)}")
        print(f"Max students per mentor: {self.config['max_students_per_mentor']}")
        print(f"Gender weight: {self.config['gender_weight']}")
        print(f"Time weight: {self.config['time_weight']}")
        print(f"Min score threshold: {self.config['min_score_threshold']}")
        print("="*70)
        
        # Q1 - Feasible matching (gender + time only)
        print("\nQ1 - Feasible Matching (gender + time)")
        print("-"*40)
        print(f"  Text weight: 0")
        q1, _, un1 = self.assign(self.students, 0)
        q1_mean = q1['score'].mean() if not q1.empty else 0
        print(f"  Assigned: {len(q1)} / {len(self.students)}")
        print(f"  Unassigned: {len(un1)}")
        print(f"  Avg score: {q1_mean:.2f}")
        
        # Q2 - Parent expectations
        print("\nQ2 - Parent Expectations")
        print("-"*40)
        text_w2 = self.config['text_weight_q2']
        print(f"  Text weight: {text_w2}")
        q2, _, un2 = self.assign(self.students, text_w2)
        q2_mean = q2['score'].mean() if not q2.empty else 0
        print(f"  Assigned: {len(q2)} / {len(self.students)}")
        print(f"  Unassigned: {len(un2)}")
        print(f"  Avg score: {q2_mean:.2f}")
        print(f"  Improvement: {q2_mean - q1_mean:+.2f}")
        
        # Q3 - Two-way fit
        print("\nQ3 - Two-Way Fit")
        print("-"*40)
        text_w3 = self.config['text_weight_q3']
        print(f"  Text weight: {text_w3}")
        q3, load, un3 = self.assign(self.students, text_w3)
        q3_mean = q3['score'].mean() if not q3.empty else 0
        print(f"  Assigned: {len(q3)} / {len(self.students)}")
        print(f"  Unassigned: {len(un3)}")
        print(f"  Avg score: {q3_mean:.2f}")
        print(f"  Improvement: {q3_mean - q2_mean:+.2f}")
        
        # Q4 - Rejection and re-matching
        print("\nQ4 - Rejection and Re-matching")
        print("-"*40)
        reject_rate = self.config['rejection_rate']
        print(f"  Rejection rate: {reject_rate*100:.0f}%")
        
        random.seed(self.config['random_seed'])
        rejected = q3.sample(frac=reject_rate)
        kept = q3.drop(rejected.index)
        
        for _, row in rejected.iterrows():
            if load.get(row['mentor_id'], 0) > 0:
                load[row['mentor_id']] -= 1
        
        rejected_students = self.students[self.students['ID'].isin(rejected['student_id'])]
        text_w4 = self.config['text_weight_q4']
        q4, _, un4 = self.assign_rejected(rejected_students, text_w4, load)
        
        final = pd.concat([kept, q4], ignore_index=True)
        final_mean = final['score'].mean() if not final.empty else 0
        
        print(f"  Rejected: {len(rejected)} students")
        print(f"  Re-assigned: {len(q4)} students")
        print(f"  Could not re-assign: {len(un4)}")
        print(f"  Final assigned: {len(final)} students")
        print(f"  Final avg score: {final_mean:.2f}")
        print(f"  Change: {final_mean - q3_mean:+.2f}")
        
        # Summary
        print("\n" + "="*70)
        print("SUMMARY")
        print("="*70)
        print(f"  Coverage: {len(final)/len(self.students)*100:.1f}% ({len(final)}/{len(self.students)})")
        if not final.empty:
            print(f"  Score range: {final['score'].min():.2f} - {final['score'].max():.2f}")
            print(f"  Score std: {final['score'].std():.2f}")
        
        mentor_load = final['mentor_id'].value_counts() if not final.empty else pd.Series()
        print(f"  Active mentors: {len(mentor_load)}/{len(self.mentors)}")
        if not mentor_load.empty:
            print(f"  Avg load: {mentor_load.mean():.1f}")
            print(f"  Max load: {mentor_load.max()}")
        
        print(f"\n  Improvement:")
        print(f"    Q1->Q2: {q2_mean - q1_mean:+.2f}")
        print(f"    Q2->Q3: {q3_mean - q2_mean:+.2f}")
        print(f"    Q3->Final: {final_mean - q3_mean:+.2f}")
        print(f"    Total: {final_mean - q1_mean:+.2f}")
        
        print("\n" + "="*70)
        print("MATCHING COMPLETE")
        print("="*70 + "\n")
        
        # Show current config
        print("\nCurrent config (edit config.json to change):")
        print(json.dumps(self.config, indent=2, ensure_ascii=False))

# ==================== RUN ====================
if __name__ == "__main__":
    Matcher().run()