import openai, dotenv
config = dotenv.dotenv_values(".env")
client = openai.OpenAI(api_key=config["OPENROUTER_API_KEY"], base_url="https://openrouter.ai/api/v1")
reply = client.chat.completions.create(model=config["OPENROUTER_MODEL"], messages=[{"role": "user", "content": "Hello!"}])
print(reply.choices[0].message.content)
