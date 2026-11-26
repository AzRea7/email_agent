"""The shape of the model's answer. Structured output means no fragile string matching."""

from typing import Literal, Optional

from pydantic import BaseModel, Field

Urgency = Literal["low", "normal", "high"]


class Classification(BaseModel):
    category: str = Field(description="Exactly one category key from the list in the instructions.")
    is_spam: bool = Field(description="True for spam, scams, phishing or unwanted cold sales pitches.")
    is_lead: bool = Field(description="True if this is a potential new customer or referral.")
    needs_reply: bool = Field(description="True if a person should write back.")
    urgency: Urgency = Field(description="high = inspector, health department, outage or angry client.")
    reason: str = Field(description="One short sentence explaining the decision.")
    contact_name: Optional[str] = Field(default=None, description="Sender's name if stated.")
    company: Optional[str] = Field(default=None, description="Sender's company or facility if stated.")
    facility_type: Optional[str] = Field(
        default=None, description="For pool leads: hotel, apartment, gym, senior living, HOA, clinic, school."
    )


FALLBACK = Classification(
    category="other",
    is_spam=False,
    is_lead=False,
    needs_reply=False,
    urgency="normal",
    reason="The model's answer couldn't be read, so this was left for a person to check.",
)
