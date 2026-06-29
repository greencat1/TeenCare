# Mentor-Student Matching Tool

Matches 2000 students to 200 mentors using configurable rules.

## Run

```bash
python matching.py
```

## Config (config.json)

```json
{
  "max_students_per_mentor": 10,
  "rejection_rate": 0.2,
  "gender_weight": 35,
  "time_weight": 50,
  "text_weight_q2": 15,
  "text_weight_q3": 30,
  "text_weight_q4": 20,
  "text_keywords": ["cảm xúc", "thói quen", "tiến độ", "hỗ trợ", "kiên nhẫn", "tự tin"],
  "min_score_threshold": 0,
  "random_seed": 42
}
```

## Overrides (overrides.json)

```json
{
  "force": [{"student_id": "...", "mentor_id": "..."}],
  "block": [{"student_id": "...", "mentor_id": "..."}],
  "exclude_students": ["..."],
  "exclude_mentors": ["..."]
}
```

## Stages

### Q1 — Feasible Matching
Hard constraints: gender + time slot must match
Text weight: 0

### Q2 — Parent Expectations
Analyzes student's expectation field
Text weight: 15

### Q3 — Two-Way Fit
Analyzes mentor (expectation + personalites) AND student (symptom + expectation)
Text weight: 30

### Q4 — Rejection & Re-matching
20% of students randomly reject, then re-assigned
Text weight: 20

## Score

SCORE = 35 + 50 + text_score

## Results

```text
Coverage: 87.1% (1741/2000)
Avg score: 86.40
Active mentors: 188/200
Avg load: 9.3
```


Edit config.json or overrides.json and re-run to apply changes.



