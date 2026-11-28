"""Public fictional demo directory. PINs are intentionally shown on the demo login."""
USERS = {
    'mfa.demo': {'username':'mfa.demo','display_name':'Maria Schmidt','role':'mfa','practitioner_id':'prac-mfa-demo','pin':'1111'},
    'dr.demo': {'username':'dr.demo','display_name':'Dr. Demo Clinician','role':'physician','practitioner_id':'prac-demo-1','pin':'2222'},
    'dr.second': {'username':'dr.second','display_name':'Dr. Jonas Weber','role':'physician','practitioner_id':'prac-second-demo','pin':'3333'},
}
PATIENTS = [
    {'id':'pat-demo-1','name':'Erika Mustermann','family':'Mustermann','given':'Erika','birthDate':'1958-03-14','case_number':'FALL-26-0001','ward':'Internal Medicine A'},
    {'id':'pat-demo-2','name':'Max Mustermann','family':'Mustermann','given':'Max','birthDate':'1961-07-02','case_number':'FALL-26-0002','ward':'Cardiology'},
    {'id':'pat-demo-3','name':'Erika Musterfrau','family':'Musterfrau','given':'Erika','birthDate':'1960-11-21','case_number':'FALL-26-0003','ward':'Internal Medicine B'},
    {'id':'pat-demo-4','name':'Anna Beispiel','family':'Beispiel','given':'Anna','birthDate':'1974-05-09','case_number':'FALL-26-0004','ward':'Neurology'},
    {'id':'pat-demo-5','name':'Paul Winter','family':'Winter','given':'Paul','birthDate':'1949-01-18','case_number':'FALL-26-0005','ward':'Geriatrics'},
    {'id':'pat-demo-6','name':'Sofia Sommer','family':'Sommer','given':'Sofia','birthDate':'1982-09-30','case_number':'FALL-26-0006','ward':'General Surgery'},
]


def public_user(username):
    return {key:value for key,value in USERS[username].items() if key != 'pin'}


def seed_all(config):
    import os
    from .fhir.client import seed_context
    selected={value.strip() for value in os.getenv('DEMO_PATIENT_IDS','').split(',') if value.strip()}
    patients=[patient for patient in PATIENTS if not selected or patient['id'] in selected]
    if not patients:raise ValueError('DEMO_PATIENT_IDS must select a known demo patient')
    for user in USERS.values():
        context={'practitioner':{'id':user['practitioner_id'],'name':user['display_name']},'patient':patients[0]}
        seed_context(context,config)
    for patient in patients[1:]:
        seed_context({'practitioner':{'id':USERS['dr.demo']['practitioner_id'],'name':USERS['dr.demo']['display_name']},'patient':patient},config)
