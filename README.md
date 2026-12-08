# Serverless Resume API (AWS SAM)

REST API serving resume data: **API Gateway -> Lambda (Python 3.12) -> DynamoDB**, protected by an API key and usage plan.

| Method | Path | Returns |
|---|---|---|
| GET | /resume | Full resume |
| GET | /resume/personal | Personal information |
| GET | /resume/experience | Work experience (newest first) |
| GET | /resume/education | Education (newest first) |
| GET | /resume/skills | Skills grouped by category |

## Deploy
```bash
sam build
sam deploy --guided          # stack name e.g. resume-api
./scripts/test_api.sh resume-api <region>
```
Edit `src/seed/resume.json` with your own details, bump `DataVersion` in `template.yaml`, and redeploy to reload the table.

## Test locally
```bash
python -m unittest discover -s tests -v
```

## Clean up
```bash
sam delete --stack-name resume-api
```
