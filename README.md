# BotTrading

Alpaca paper trading client. Connects to the Alpaca API to query account status, buying power, and portfolio value.

## Setup

```bash
pip install alpaca-py python-dotenv
```

Create a `.env` file with your Alpaca API credentials:

```
APCA_API_KEY_ID=your_key_here
APCA_API_SECRET_KEY=your_secret_here
```

Get your keys from [alpaca.markets](https://alpaca.markets) → Paper Trading → API Keys.

## Usage

```bash
python client.py
```

Example output:

```
Account status : ACTIVE
Buying power   : $100,000.00
Portfolio value: $100,000.00
```
