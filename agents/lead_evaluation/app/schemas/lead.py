from enum import Enum
from typing import Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field, model_validator


class MainGoal(str, Enum):
    GET_JOB_IN_AI_DATA = "get_job_in_ai_data"
    HIGHER_SALARY_BETTER_ROLE = "higher_salary_better_role"
    START_EARNING_RESTART_CAREER = "start_earning_restart_career"
    LEARN_NEW_SKILL = "learn_new_skill"
    FREELANCING_GROW_BUSINESS = "freelancing_grow_business"


class InterestedProgram(str, Enum):
    DATA_SCIENCE_AI = "data_science_ai"
    MACHINE_LEARNING = "machine_learning"
    GENERATIVE_AI_LLMS = "generative_ai_llms"
    AI_AGENTS_AUTOMATION = "ai_agents_automation"
    DATA_ANALYTICS = "data_analytics"
    PYTHON_WITH_AI = "python_with_ai"
    DIGITAL_MARKETING_AI = "digital_marketing_ai"
    NOT_SURE = "not_sure"


class JoiningTimeline(str, Enum):
    IMMEDIATELY = "immediately"
    WITHIN_1_MONTH = "within_1_month"
    ONE_TO_THREE_MONTHS = "1_to_3_months"
    JUST_EXPLORING = "just_exploring"


class StudentFresher(BaseModel):
    model_config = ConfigDict(extra="forbid")

    study_status: Optional[str] = None
    stream: Optional[str] = None
    course_degree: Optional[str] = None
    passing_year: Optional[str] = None
    college_university: Optional[str] = None


class WorkingProfessional(BaseModel):
    model_config = ConfigDict(extra="forbid")

    highest_qualification: Optional[str] = None
    work_category: Optional[str] = None
    job_role: Optional[str] = None
    company: Optional[str] = None
    experience: Optional[str] = None
    current_salary: Optional[str] = None


class HomemakerCareerRestart(BaseModel):
    model_config = ConfigDict(extra="forbid")

    highest_qualification: Optional[str] = None
    career_break: Optional[str] = None


class BusinessFreelancer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    work_description: Optional[str] = None
    business_name: Optional[str] = None
    highest_qualification: Optional[str] = None


class PersonalInformation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: Optional[str] = None
    mobile: Optional[str] = None
    email: Optional[EmailStr] = None
    city: Optional[str] = None
    state: Optional[str] = None
    gender: Optional[str] = None


class EducationWork(BaseModel):
    model_config = ConfigDict(extra="forbid")

    student_fresher: Optional[StudentFresher] = None
    working_professional: Optional[WorkingProfessional] = None
    homemaker_career_restart: Optional[HomemakerCareerRestart] = None
    business_freelancer: Optional[BusinessFreelancer] = None

    @model_validator(mode="after")
    def validate_single_work_category(self):
        selected_categories = [
            self.student_fresher,
            self.working_professional,
            self.homemaker_career_restart,
            self.business_freelancer,
        ]

        if sum(category is not None for category in selected_categories) > 1:
            raise ValueError(
                "Only one education/work category can be submitted."
            )

        return self


class CandidateGoals(BaseModel):
    model_config = ConfigDict(extra="forbid")

    main_goal: MainGoal
    interested_program: InterestedProgram
    joining_timeline: JoiningTimeline
    additional_question: Optional[str] = Field(
        default=None,
        max_length=5000,
    )

    preferred_language: Optional[str] = None
    best_time_to_call: Optional[str] = None
    contact_consent: Optional[bool] = None


class LeadEvaluationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    personal_information: Optional[PersonalInformation] = None
    education_work: Optional[EducationWork] = None
    candidate_goals: CandidateGoals
