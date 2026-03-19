import os
import logging
from functools import lru_cache
from typing import Optional, Type

from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import Runnable
from langchain_core.output_parsers import PydanticOutputParser
from langchain_openai import ChatOpenAI
from src.infrastructure.llm_providers.azure.client import AzureChatHandler
from src.infrastructure.llm_providers.groq.client import GroqChatHandler
from src.app.graph.constants import PythonCodeDataVisualizationResponse, SQLQueryResponse

logger = logging.getLogger(__name__)

# Schemas com strings longas (SQL, código Python) quebram tool calling da OpenAI (400 tool_use_failed).
# Para estes, usar PydanticOutputParser (texto + parse) em vez de with_structured_output.
_PARSER_ONLY_SCHEMAS = (PythonCodeDataVisualizationResponse, SQLQueryResponse)
logging.basicConfig(level=logging.INFO)

def get_llm(provider: str = "azure", model: Optional[str] = None, temperature: float = 0.0):
    """
    Retorna um LLM configurado.
    """
    try:
        if provider == "azure":
            azure_handler = AzureChatHandler()
            
            if model == "azure_41_model":
                return azure_handler.gpt41_model(temperature=temperature)
            elif model == "azure_o3_mini_model":
                return azure_handler.o3_mini_model()
            else:
                # Modelo padrão do Azure
                return azure_handler.gpt41_model(temperature=temperature)
                
        elif provider == "groq":
            groq_handler = GroqChatHandler()
            
            if model == "groq_gpt_oss_model":
                return groq_handler.get_model(model_name="openai/gpt-oss-120b", temperature=temperature)
            elif model == "groq_qwen_32b":
                return groq_handler.get_model(model_name="qwen/qwen3-32b", temperature=temperature)
            elif model == "groq_llama_70b":
                return groq_handler.get_model(model_name="llama-3.3-70b-versatile", temperature=temperature)
            else:
                # Modelo padrão do Groq (GPT-OSS para texto)
                return groq_handler.get_model(model_name="openai/gpt-oss-120b", temperature=temperature)
        else:
            raise ValueError(f"Provedor desconhecido: {provider}")
            
    except Exception as e:
        logging.warning(f"Erro ao carregar modelo '{model}' com provedor '{provider}': {e}")
        logging.info("Tentando fallback para provedores alternativos...")

        try:
            # Preferir Groq quando a chave existir.
            if os.getenv("GROQ_API_KEY"):
                groq_handler = GroqChatHandler()
                return groq_handler.get_model(model_name="openai/gpt-oss-120b", temperature=temperature)
        except Exception as groq_fallback_error:
            logging.error(f"Falha no fallback para Groq: {groq_fallback_error}")

        try:
            # Fallback GPT via OpenAI quando a chave existir.
            if os.getenv("OPENAI_API_KEY"):
                openai_model = os.getenv("OPENAI_CHAT_MODEL", "gpt-4o-mini")
                return ChatOpenAI(model=openai_model, temperature=temperature)
        except Exception as openai_fallback_error:
            logging.error(f"Falha no fallback para OpenAI: {openai_fallback_error}")

        raise RuntimeError("Nenhum modelo pôde ser carregado (verifique GROQ_API_KEY/OPENAI_API_KEY).")


def create_chain(
    system_prompt: str,
    pydantic_object: Optional[Type] = None,
    provider: str = "groq",
    model: Optional[str] = None,
) -> Runnable:
    """
    Cria uma cadeia LCEL (Prompt -> LLM), opcionalmente com structured output.
    """
    llm = get_llm(provider=provider, model=model, temperature=0.0)
    prompt = ChatPromptTemplate.from_messages([
        ("system", system_prompt)
    ])

    if pydantic_object:
        if pydantic_object in _PARSER_ONLY_SCHEMAS:
            try:
                structured = PydanticOutputParser(pydantic_object=pydantic_object)
                prompt_template = prompt.partial(
                    format_instructions=structured.get_format_instructions()
                )
                return prompt_template | llm | structured
            except Exception as e:
                logger.warning(
                    f"PydanticOutputParser falhou para {pydantic_object.__name__}: {e}"
                )
                return prompt | llm

        # Demais schemas: saída estruturada nativa (OpenAI / Groq) costuma ser mais estável.
        try:
            if hasattr(llm, "with_structured_output"):
                structured = llm.with_structured_output(pydantic_object)
                return prompt | structured
        except Exception as e:
            logger.warning(f"with_structured_output indisponível: {e}")
        try:
            structured = PydanticOutputParser(pydantic_object=pydantic_object)
            prompt_template = prompt.partial(format_instructions=structured.get_format_instructions())
            return prompt_template | llm | structured
        except Exception as e:
            logger.warning(f"Structured output indisponível, fallback para texto. Motivo: {e}")
            return prompt | llm
    
    return prompt | llm


if __name__ == "__main__":
    # python -m src.infrastructure.llm_providers.llm_fabric
    print("=== Testando Azure ===")
    try:
        llm = get_llm(provider="azure", model="azure_41_model", temperature=0.0)
        response = llm.invoke("What is the capital of France?")
        print(f"Azure Response: {response.content}")
    except Exception as e:
        print(f"Erro no Azure: {e}")
    
    print("\n=== Testando Groq ===")
    try:
        llm = get_llm(provider="groq", model="groq_gpt_4o_mini_model", temperature=0.0)
        response = llm.invoke("What is the capital of France?")
        print(f"Groq Response: {response.content}")
    except Exception as e:
        print(f"Erro no Groq: {e}")
    
    print("\n=== Testando Chain ===")
    try:
        chain = create_chain(
            system_prompt="You are a helpful assistant.", 
            provider="azure", 
            model="azure_41_model"
        )
        response = chain.invoke({"messages": [{"role": "user", "content": "What is the capital of France?"}]})
        print(f"Chain Response: {response.content}")
    except Exception as e:
        print(f"Erro na Chain: {e}")