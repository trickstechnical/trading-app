# Import the required module from the fyers_apiv3 package
from fyers_apiv3 import fyersModel

# Define your Fyers API credentials
client_id = "8ABSMRGJGK-100"  # Replace with your client ID
secret_key = "0TSISOEL3B"  # Replace with your secret key
redirect_uri = (
    "https://trade.fyers.in/api-login/redirect-uri/index.html"  # Replace with your redirect URI
)
response_type = "code"
grant_type = "authorization_code"

# The authorization code received from Fyers after the user grants access
auth_code = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJhcHBfaWQiOiI4QUJTTVJHSkdLIiwidXVpZCI6IjZkYzM3YmZhZDExNDQ4ODY5ZWFlYjY5ZjM1NWQzYjIyIiwiaXBBZGRyIjoiIiwibm9uY2UiOiIiLCJzY29wZSI6IiIsImRpc3BsYXlfbmFtZSI6IkZBTDE5MjE2Iiwib21zIjoiSzEiLCJoc21fa2V5IjoiNzQ3ZTVlY2VhODMxNjYyNTM3ZTRiYWRjZTY4YmIxYWU4OTRlYzJmZmQxMjI0ZDFiYTRiYjE1OTYiLCJpc0RkcGlFbmFibGVkIjoiTiIsImlzTXRmRW5hYmxlZCI6Ik4iLCJhdWQiOiJbXCJkOjFcIixcImQ6MlwiLFwieDowXCIsXCJ4OjFcIl0iLCJleHAiOjE3OTcwMDA5MTcsImlhdCI6MTc5Njk3MDkxNywiaXNzIjoiYXBpLmxvZ2luLmZ5ZXJzLmluIiwibmJmIjoxNzk2OTcwOTE3LCJzdWIiOiJhdXRoX2NvZGUifQ.LMZ88GfzhongV1Q8sO0Es8ppVSil1BBoTcivpj2DvO0"

# Create a session object to handle the Fyers API authentication and token generation
session = fyersModel.SessionModel(
    client_id=client_id,
    secret_key=secret_key,
    redirect_uri=redirect_uri,
    response_type=response_type,
    grant_type=grant_type,
)

# Set the authorization code in the session object
session.set_token(auth_code)

# Generate the access token using the authorization code
response = session.generate_token()

# Print the response, which should contain the access token and other details
print(response)
