"""Location service using OpenAI to lookup city and state from zipcode."""
import json
import logging
from typing import Optional, Dict, Any
from app.config import settings

logger = logging.getLogger(__name__)


class LocationService:
    """Service for looking up location information using OpenAI."""
    
    def __init__(self):
        self.openai_client = None
        
        if settings.openai_api_key:
            # Skip if using placeholder key
            if settings.openai_api_key == "your_openai_api_key_here":
                logger.warning("Using placeholder OpenAI API key. Location lookup disabled.")
                return
            
            try:
                from openai import OpenAI
                self.openai_client = OpenAI(
                    api_key=settings.openai_api_key,
                    max_retries=2,
                    timeout=30.0
                )
            except ImportError:
                logger.warning("openai package not installed. Location lookup disabled.")
            except Exception as e:
                logger.warning(f"Failed to initialize OpenAI client: {e}")
    
    def lookup_city_state_from_zipcode(self, zipcode: str) -> Optional[Dict[str, Any]]:
        """
        Lookup city and state from a US zipcode using OpenAI.
        
        Args:
            zipcode: 5-digit US zipcode
            
        Returns:
            Dict with 'city' and 'state' keys, or None if lookup fails
        """
        if not self.openai_client:
            logger.error("OpenAI client not initialized")
            return None
        
        # Validate zipcode format (5 digits)
        zipcode = zipcode.strip()
        if not zipcode.isdigit() or len(zipcode) != 5:
            logger.error(f"Invalid zipcode format: {zipcode}")
            return None
        
        try:
            prompt = f"""Given the US zipcode {zipcode}, provide the city name and state abbreviation (2 letters) in JSON format.
Example format: {{"city": "San Francisco", "state": "CA"}}
Only return valid JSON, no additional text."""

            response = self.openai_client.chat.completions.create(
                model=settings.openai_model,
                messages=[
                    {"role": "system", "content": "You are a helpful assistant that provides accurate US location information. Always respond with valid JSON only."},
                    {"role": "user", "content": prompt}
                ],
                temperature=0.1,  # Low temperature for accuracy
                max_completion_tokens=50,
                extra_body={"reasoning_effort": "none"},
            )
            
            content = response.choices[0].message.content.strip()
            
            # Parse JSON response
            # Remove markdown code blocks if present
            if content.startswith("```"):
                content = content.split("```")[1]
                if content.startswith("json"):
                    content = content[4:]
                content = content.strip()
            
            result = json.loads(content)
            
            # Validate response
            if "city" in result and "state" in result:
                # Ensure state is uppercase and 2 letters
                state = result["state"].upper()[:2]
                city = result["city"].strip()
                
                return {
                    "city": city,
                    "state": state,
                    "zipcode": zipcode
                }
            else:
                logger.error(f"Invalid response format from OpenAI: {result}")
                return None
                
        except json.JSONDecodeError as e:
            logger.error(f"Failed to parse OpenAI response as JSON: {e}, content: {content}")
            return None
        except Exception as e:
            logger.error(f"Error looking up location from zipcode {zipcode}: {e}")
            return None


location_service = LocationService()

