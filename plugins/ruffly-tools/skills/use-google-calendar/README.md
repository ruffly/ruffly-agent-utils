# Using Google Calendar Skill

This skill enables Claude to manage Google Calendar events, scheduling, and access control using the `ruffly-google-calendar` CLI.

## Example Prompts

### Scheduling Meetings

```
Schedule a meeting with john@company.com tomorrow at 2pm called "Project Kickoff" with a Google Meet link
```

```
Create a recurring standup meeting every weekday at 9:30am with the engineering team
```

```
Set up a bi-weekly sprint planning meeting on Mondays at 10am with Meet
```

### Checking Your Schedule

```
What's on my calendar today?
```

```
Show me my meetings for this week
```

```
Do I have any conflicts between 2pm and 4pm tomorrow?
```

```
Find all my meetings with "demo" in the title
```

### Managing Events

```
Move my 3pm meeting to 4pm
```

```
Cancel the team sync meeting on Friday
```

```
Add a reminder 30 minutes before my interview tomorrow
```

```
Add Sarah to the product review meeting
```

### Recurring Events

```
Create a daily check-in at 9am for the next 2 weeks
```

```
Set up a monthly 1:1 with my manager on the first Monday of each month
```

```
Show me all instances of my weekly team meeting for the next month
```

### Calendar Sharing

```
Share my project calendar with the marketing team as viewers
```

```
Give editor access to my calendar to assistant@company.com
```

```
Who has access to my primary calendar?
```

```
Remove john@company.com's access to my calendar
```

### Availability & Planning

```
Check if the conference room is available tomorrow between 2-4pm
```

```
When is everyone free for a team meeting next week?
```

```
Block off Wednesday mornings for focus time
```

### Quick Scheduling

```
Add lunch with Sarah tomorrow at noon
```

```
Put a reminder on my calendar for the contract renewal on June 1st
```

```
Schedule a call with the vendor next Tuesday at 3pm
```

## Use Cases

### Product Manager
- Set up sprint ceremonies (planning, retro, standup)
- Schedule stakeholder demos with Meet links
- Block focus time for roadmap planning
- Check team availability before scheduling

### Sales
- Schedule prospect demos with Google Meet
- Set follow-up reminders after calls
- Share deal room calendars with CSMs
- View today's calls at a glance

### Customer Success
- Create QBR series with customers
- Set renewal reminders months in advance
- Schedule onboarding session sequences
- Share customer calendars with account teams

### Engineering
- Set on-call rotation reminders
- Block deployment windows
- Schedule incident reviews
- Set up recurring 1:1s with manager

### Marketing
- Plan campaign launch events
- Schedule recurring content planning meetings
- Share marketing calendar with sales
- Set webinar series with Meet links

## Tips for Better Prompts

1. **Be specific about time**: "tomorrow at 2pm" works better than "sometime tomorrow"
2. **Mention attendees by email**: "with john@company.com" ensures correct invites
3. **Specify recurrence clearly**: "every Monday and Wednesday" or "daily for 2 weeks"
4. **Ask for Meet when needed**: "with a video call" or "with Google Meet"
5. **Reference calendars by name**: "on my work calendar" if you have multiple
