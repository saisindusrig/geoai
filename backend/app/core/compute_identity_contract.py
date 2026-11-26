"""Offline Compute Engine binding checks; not a token decoder or runtime mode.

Claims MUST originate from official google-auth signature/audience verification.
No metadata, Firebase, credential discovery or network calls are implemented.
Managed Cloud Run mode remains unchanged and cannot admit this contract.
"""
import math
import re
PROJECT='struvocivil-918c9'
NUMBER='811049052914'
class ComputeIdentityRejected(RuntimeError):pass
def validate_claims(claims,approval,audience,now):
    def reject():raise ComputeIdentityRejected('COMPUTE_IDENTITY_NOT_QUALIFIED')
    if (approval.get('project')!=PROJECT or approval.get('project_number')!=NUMBER
        or not re.fullmatch(r'asia-south1-[abc]',approval.get('zone',''))
        or not re.fullmatch(r'[0-9]{15,25}',approval.get('subject',''))
        or not re.fullmatch(r'[0-9]{1,25}',approval.get('instance_id',''))
        or not re.fullmatch(r'struvocivil-[a-z0-9-]+@struvocivil-918c9\.iam\.gserviceaccount\.com',approval.get('email',''))
        or not re.fullmatch(r'struvocivil-[a-z0-9-]+',approval.get('instance_name',''))):reject()
    if not isinstance(audience,str) or not audience.startswith('https://struvocivil.com/internal/compute-staging/') or not re.fullmatch(r'[A-Za-z0-9_-]{32}',audience.rsplit('/',1)[-1]):reject()
    ce=claims.get('google',{}).get('compute_engine',{})
    if (claims.get('iss')!='https://accounts.google.com' or claims.get('aud')!=audience
        or claims.get('email')!=approval['email'] or claims.get('sub')!=approval['subject'] or claims.get('email_verified') is not True
        or any(type(claims.get(k)) not in (int,float) or not math.isfinite(claims[k]) for k in ('iat','exp'))
        or not 0<=claims['iat']<=now<claims['exp']<=now+3660
        or ce.get('project_id')!=PROJECT or str(ce.get('project_number'))!=NUMBER
        or str(ce.get('instance_id'))!=approval['instance_id'] or ce.get('instance_name')!=approval['instance_name']
        or ce.get('zone')!=approval['zone']):reject()
    return True
