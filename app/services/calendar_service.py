from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request
from googleapiclient.discovery import build
from datetime import datetime, timedelta
import os
import pickle
from app.config import config

SCOPES = ['https://www.googleapis.com/auth/calendar']

class GoogleCalendarService:
    def __init__(self):
        self.service = self._authenticate()
        self.calendar_id = config.GOOGLE_CALENDAR_ID
    
    def _authenticate(self):
        """Authenticate with Google Calendar API"""
        creds = None
        
        # Check if token.pickle exists
        if os.path.exists('token.pickle'):
            with open('token.pickle', 'rb') as token:
                creds = pickle.load(token)
        
        # If no valid credentials, let user log in
        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                creds.refresh(Request())
            else:
                flow = InstalledAppFlow.from_client_secrets_file(
                    config.GOOGLE_CALENDAR_CREDENTIALS_PATH, SCOPES)
                creds = flow.run_local_server(port=0)
            
            # Save credentials for next run
            with open('token.pickle', 'wb') as token:
                pickle.dump(creds, token)
        
        return build('calendar', 'v3', credentials=creds)
    
    async def create_appointment(
        self, 
        customer_name: str,
        phone: str,
        appointment_type: str,
        vehicle_info: str,
        preferred_date: str,
        preferred_time: str,
        duration_minutes: int = 60
    ) -> dict:
        """Create a Google Calendar event"""
        try:
            # Parse date and time
            date_time_str = f"{preferred_date} {preferred_time}"
            start_time = datetime.strptime(date_time_str, "%Y-%m-%d %H:%M")
            end_time = start_time + timedelta(minutes=duration_minutes)
            
            event = {
                'summary': f'{appointment_type.upper()}: {customer_name} - {vehicle_info}',
                'description': f"""Customer: {customer_name}
Phone: {phone}
Type: {appointment_type}
Vehicle: {vehicle_info}
                """,
                'start': {
                    'dateTime': start_time.isoformat(),
                    'timeZone': 'America/Chicago',
                },
                'end': {
                    'dateTime': end_time.isoformat(),
                    'timeZone': 'America/Chicago',
                },
                'reminders': {
                    'useDefault': False,
                    'overrides': [
                        {'method': 'email', 'minutes': 24 * 60},
                        {'method': 'popup', 'minutes': 60},
                    ],
                },
            }
            
            event = self.service.events().insert(
                calendarId=self.calendar_id,
                body=event
            ).execute()
            
            return {
                'event_id': event.get('id'),
                'status': 'created',
                'html_link': event.get('htmlLink')
            }
            
        except Exception as e:
            print(f"Google Calendar Error: {e}")
            return {'event_id': None, 'status': 'error', 'error': str(e)}
    
    async def check_availability(self, date: str) -> list:
        """Check available time slots for a given date"""
        try:
            start_of_day = f"{date}T08:00:00-05:00"  # 8 AM
            end_of_day = f"{date}T19:00:00-05:00"    # 7 PM
            
            events_result = self.service.events().list(
                calendarId=self.calendar_id,
                timeMin=start_of_day,
                timeMax=end_of_day,
                singleEvents=True,
                orderBy='startTime'
            ).execute()
            
            events = events_result.get('items', [])
            return events
            
        except Exception as e:
            print(f"Calendar Availability Error: {e}")
            return []