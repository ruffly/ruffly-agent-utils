# ruffly-bigquery

BigQuery CLI wrapper using the `bq` command-line tool with JSON output.

## Installation

```bash
pip install "git+https://github.com/ruffly/ruffly-utils.git"
```

## Prerequisites

```bash
# Install Google Cloud SDK (includes bq tool)
brew install google-cloud-sdk

# Authenticate
gcloud auth login
gcloud auth application-default login
```

## Configuration

```bash
# Set default project
ruffly-bigquery config set-project my-project-123

# Show current configuration
ruffly-bigquery config show
```

## Auth Type

This utility uses **team** auth type (shared GCP project credentials).

## Commands

### Info & Config

```bash
# Check bq tool status
ruffly-bigquery info

# Set default project
ruffly-bigquery config set-project PROJECT_ID

# Show configuration
ruffly-bigquery config show
```

### Queries

```bash
# Run a query
ruffly-bigquery query "SELECT * FROM dataset.table LIMIT 10"

# Dry run (validate query, estimate bytes)
ruffly-bigquery query "SELECT COUNT(*) FROM dataset.table" --dry-run

# Limit results
ruffly-bigquery query "SELECT * FROM dataset.table" --max-rows 500

# Use legacy SQL
ruffly-bigquery query "SELECT * FROM [dataset.table]" --legacy-sql
```

### Datasets

```bash
# List datasets
ruffly-bigquery datasets list

# Show dataset info
ruffly-bigquery datasets show my_dataset

# Create dataset
ruffly-bigquery datasets create my_dataset
ruffly-bigquery datasets create my_dataset -d "Description" -l EU

# Delete dataset (requires confirmation)
ruffly-bigquery datasets delete my_dataset --dry-run
ruffly-bigquery datasets delete my_dataset --confirm
ruffly-bigquery datasets delete my_dataset --recursive --confirm  # Include tables
```

### Tables

```bash
# List tables in dataset
ruffly-bigquery tables list my_dataset

# Show table info
ruffly-bigquery tables show dataset.table

# Get table schema
ruffly-bigquery tables schema dataset.table

# Preview rows
ruffly-bigquery tables head dataset.table -n 20

# Create table
ruffly-bigquery tables create dataset.table -s "name:STRING,age:INT64,email:STRING"

# Delete table (requires confirmation)
ruffly-bigquery tables delete dataset.table --dry-run
ruffly-bigquery tables delete dataset.table --confirm
```

### Jobs

```bash
# List recent jobs
ruffly-bigquery jobs list

# Show job details
ruffly-bigquery jobs show bqjob_r123

# Cancel running job
ruffly-bigquery jobs cancel bqjob_r123
```

### Data Operations

```bash
# Load data from local file
ruffly-bigquery data load dataset.table data.csv
ruffly-bigquery data load dataset.table data.json -f json

# Load from GCS
ruffly-bigquery data load dataset.table gs://bucket/data.csv

# Replace existing data
ruffly-bigquery data load dataset.table data.csv --replace

# Export to GCS
ruffly-bigquery data export dataset.table gs://bucket/export.csv

# Insert rows directly
ruffly-bigquery data insert dataset.table -r '[{"name":"Alice","age":30}]'
```

## Output Format

All commands output JSON:

```json
{
  "dataset_id": "my_dataset",
  "project_id": "my-project",
  "location": "US",
  "created": "2024-01-15T10:30:00Z"
}
```
