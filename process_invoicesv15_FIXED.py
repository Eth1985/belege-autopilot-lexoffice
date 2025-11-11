import os
import json
import hashlib
import logging
import requests
from datetime import datetime
import shutil
import re

class InvoiceProcessor:
    def __init__(self, api_key=None):
        self.api_key = api_key
        self.base_url = "https://api.lexoffice.io/v1"

        self.folders = {
            'drop': 'drop_here',
            'processed': 'processed'
        }
        self.create_folders()

        log_filename = f'upload_log_{datetime.now().strftime("%Y-%m-%d_%H-%M")}.txt'
        logging.basicConfig(
            filename=log_filename,
            level=logging.INFO,
            format='%(asctime)s - %(message)s',
            filemode='w'
        )

        console = logging.StreamHandler()
        console.setLevel(logging.INFO)
        logging.getLogger('').addHandler(console)

        self.tracking_file = 'tracking.json'
        self.processed_hashes = self.load_tracking()

    def create_folders(self):
        for folder in self.folders.values():
            os.makedirs(folder, exist_ok=True)

    def load_tracking(self):
        if os.path.exists(self.tracking_file):
            with open(self.tracking_file, 'r') as f:
                return json.load(f)
        return {}

    def save_tracking(self):
        with open(self.tracking_file, 'w') as f:
            json.dump(self.processed_hashes, f, indent=2)

    def get_file_hash(self, filepath):
        try:
            with open(filepath, 'rb') as f:
                return hashlib.md5(f.read()).hexdigest()
        except Exception as e:
            logging.error(f"ERROR generating hash for {filepath}: {str(e)}")
            return None

    def is_duplicate(self, filepath):
        file_hash = self.get_file_hash(filepath)
        if not file_hash:
            return False
        return file_hash in self.processed_hashes

    def parse_german_amount(self, amount_str):
        """
        Parse German number format correctly:
        - 34,50 → 34.50
        - 2.286,36 → 2286.36
        - 1.234.567,89 → 1234567.89
        """
        if not amount_str:
            return None

        try:
            # Remove all thousand separators (periods)
            # Keep only the last comma (decimal separator)
            amount_str = amount_str.strip()

            # If there's a comma, it's the decimal separator
            if ',' in amount_str:
                # Remove all periods (thousand separators)
                amount_str = amount_str.replace('.', '')
                # Replace comma with period (decimal point)
                amount_str = amount_str.replace(',', '.')
            # If there's no comma but there's a period, it's already in English format
            # (or it's a thousand separator which we should remove if there are more digits after)

            return float(amount_str)
        except ValueError as e:
            logging.warning(f"Failed to parse amount '{amount_str}': {e}")
            return None

    def extract_metadata_from_pdf(self, filepath):
        """Extract vendor, amount, date, payment info from PDF"""
        metadata = {}

        try:
            import PyPDF2

            with open(filepath, 'rb') as file:
                pdf_reader = PyPDF2.PdfReader(file)
                text = ""
                for page in pdf_reader.pages:
                    text += page.extract_text()

                # Extract vendor
                if re.search(r'dhl|deutsche\s+post', text, re.IGNORECASE):
                    if 'paket' in text.lower():
                        metadata['vendor'] = 'DHL Paket GmbH'
                    else:
                        metadata['vendor'] = 'Deutsche Post AG'

                vendor_patterns = [
                    (r'amazon', 'Amazon'),
                    (r'google', 'Google'),
                    (r'shopify', 'Shopify'),
                    (r'paypal', 'PayPal'),
                    (r'microsoft', 'Microsoft'),
                    (r'apple', 'Apple'),
                ]

                for pattern, vendor_name in vendor_patterns:
                    if re.search(pattern, text, re.IGNORECASE):
                        metadata['vendor'] = vendor_name
                        break

                # Extract amount with FIXED German number parsing
                # IMPORTANT: Prioritize "Rechnungsbetrag (inklusive Umsatzsteuer)" = gross total
                amount_patterns = [
                    r'rechnungsbetrag\s*\([^)]*inklusive[^)]*umsatzsteuer[^)]*\)\s*([\d.,]+)\s*(?:€|eur)',  # "Rechnungsbetrag (inklusive Umsatzsteuer) 35,49 EUR"
                    r'rechnungsbetrag.*?inklusive.*?([\d.,]+)\s*(?:€|eur)',
                    r'gesamtsumme\s+in\s+eur\s+([\d.,]+)\s*(?:€|eur)',
                    r'gesamtsumme.*?([\d.,]+)\s*(?:€|eur)',
                    r'rechnungsbetrag.*?([\d.,]+)\s*(?:€|eur)',
                    r'endbetrag.*?([\d.,]+)\s*(?:€|eur)',
                    r'zu\s+zahlen.*?([\d.,]+)\s*(?:€|eur)',
                    r'betrag.*?([\d.,]+)\s*(?:€|eur)',
                    r'summe.*?([\d.,]+)\s*(?:€|eur)',
                ]

                for pattern in amount_patterns:
                    match = re.search(pattern, text, re.IGNORECASE)
                    if match:
                        amount_str = match.group(1)
                        parsed_amount = self.parse_german_amount(amount_str)
                        if parsed_amount:
                            metadata['totalGrossAmount'] = parsed_amount
                            logging.info(f"Parsed amount: '{amount_str}' → {parsed_amount} (pattern: {pattern})")
                            break

                # Extract invoice date
                german_months = {
                    'januar': '01', 'jan': '01',
                    'februar': '02', 'feb': '02',
                    'märz': '03', 'mär': '03', 'mar': '03',
                    'april': '04', 'apr': '04',
                    'mai': '05',
                    'juni': '06', 'jun': '06',
                    'juli': '07', 'jul': '07',
                    'august': '08', 'aug': '08',
                    'september': '09', 'sep': '09', 'sept': '09',
                    'oktober': '10', 'okt': '10', 'oct': '10',
                    'november': '11', 'nov': '11',
                    'dezember': '12', 'dez': '12', 'dec': '12'
                }

                date_patterns = [
                    r'rechnungsdatum[:\s.]*(\d{1,2})[.\s]*(\w+)[.\s]*(\d{4})',
                    r'datum[:\s.]*(\d{1,2})[.\s]*(\w+)[.\s]*(\d{4})',
                    r'(\d{1,2})\.\s*(\w+)\.\s*(\d{4})',
                    r'(\d{1,2})\.(\d{1,2})\.(\d{4})'
                ]

                for pattern in date_patterns:
                    match = re.search(pattern, text, re.IGNORECASE)
                    if match:
                        day, month_or_name, year = match.groups()
                        try:
                            month_clean = month_or_name.lower().rstrip('.')
                            if month_clean in german_months:
                                month = german_months[month_clean]
                            else:
                                month = month_or_name.zfill(2)

                            metadata['voucherDate'] = f"{year}-{month}-{day.zfill(2)}"
                            logging.info(f"Extracted date: {metadata['voucherDate']}")
                            break
                        except:
                            continue

                # Extract invoice number
                invoice_patterns = [
                    r'rechnungsnummer:?\s*(\d+)',
                    r'rechnung\s+nr\.?\s*(\d+)',
                    r'invoice\s+(?:number|no)\.?\s*([A-Z0-9-]+)'
                ]

                for pattern in invoice_patterns:
                    match = re.search(pattern, text, re.IGNORECASE)
                    if match:
                        metadata['voucherNumber'] = match.group(1)
                        break

                # Extract payment due date for transaction matching
                due_date_patterns = [
                    r'f[aä]llig(?:keit)?sdatum[:\s.]*(\d{1,2})[.\s]*(\w+)[.\s]*(\d{4})',
                    r'zahlbar\s+bis[:\s.]*(\d{1,2})[.\s]*(\w+)[.\s]*(\d{4})',
                    r'zahlung\s+bis[:\s.]*(\d{1,2})[.\s]*(\w+)[.\s]*(\d{4})',
                    r'due\s+date[:\s.]*(\d{1,2})[.\s]*(\w+)[.\s]*(\d{4})'
                ]

                for pattern in due_date_patterns:
                    match = re.search(pattern, text, re.IGNORECASE)
                    if match:
                        day, month_or_name, year = match.groups()
                        try:
                            month_clean = month_or_name.lower().rstrip('.')
                            if month_clean in german_months:
                                month = german_months[month_clean]
                            else:
                                month = month_or_name.zfill(2)

                            metadata['dueDate'] = f"{year}-{month}-{day.zfill(2)}"
                            logging.info(f"Extracted due date: {metadata['dueDate']}")
                            break
                        except:
                            continue

                # Extract IBAN for payment matching
                iban_pattern = r'\b([A-Z]{2}\d{2}[\s]?[\dA-Z]{4}[\s]?[\dA-Z]{4}[\s]?[\dA-Z]{4}[\s]?[\dA-Z]{4}[\s]?[\dA-Z]{0,2})\b'
                iban_match = re.search(iban_pattern, text)
                if iban_match:
                    iban = iban_match.group(1).replace(' ', '')
                    metadata['paymentIBAN'] = iban
                    logging.info(f"Extracted IBAN: {iban}")

        except ImportError:
            logging.warning("PyPDF2 not available - install with: pip install PyPDF2")
        except Exception as e:
            logging.warning(f"PDF extraction failed: {str(e)}")

        return metadata

    def extract_metadata_from_filename(self, filename):
        """Extract vendor, amount, date from filename patterns"""
        metadata = {}
        name = filename.replace('.pdf', '').replace('.PDF', '')

        # Pattern: YYYYMMDD_Vendor_Amount or YYYY-MM-DD_Vendor_Amount
        date_vendor_pattern = r'(\d{4}[-_]?\d{2}[-_]?\d{2})[-_]([^_]+?)(?:[-_].*?)?[-_]([\d.,]+)\s*EUR'
        match = re.search(date_vendor_pattern, name, re.IGNORECASE)

        if match:
            date_str = match.group(1).replace('_', '-').replace('--', '-')
            vendor = match.group(2)
            amount_str = match.group(3)

            try:
                if len(date_str) == 8:
                    date_obj = datetime.strptime(date_str, '%Y%m%d')
                else:
                    date_obj = datetime.strptime(date_str, '%Y-%m-%d')
                metadata['voucherDate'] = date_obj.strftime('%Y-%m-%d')
            except:
                pass

            vendor = vendor.replace('_', ' ').strip()
            metadata['vendor'] = vendor

            # Use the FIXED German number parser
            parsed_amount = self.parse_german_amount(amount_str)
            if parsed_amount:
                metadata['totalGrossAmount'] = parsed_amount

        return metadata

    def find_or_create_vendor_contact(self, vendor_name):
        """Find existing vendor contact or create new one"""
        if not vendor_name:
            return None

        headers = {
            'Authorization': f'Bearer {self.api_key}',
            'Accept': 'application/json'
        }

        try:
            search_response = requests.get(
                f'{self.base_url}/contacts',
                headers=headers,
                params={'name': vendor_name, 'vendor': 'true'},
                timeout=30
            )

            if search_response.status_code == 200:
                contacts = search_response.json().get('content', [])
                for contact in contacts:
                    if contact.get('roles', {}).get('vendor'):
                        logging.info(f"Found existing vendor contact: {vendor_name}")
                        return contact['id']

            contact_data = {
                "roles": {"vendor": {}},
                "company": {"name": vendor_name}
            }

            if vendor_name == 'Google':
                contact_data["company"]["vatRegistrationId"] = "IE3668997OH"

            create_response = requests.post(
                f'{self.base_url}/contacts',
                headers={**headers, 'Content-Type': 'application/json'},
                json=contact_data,
                timeout=30
            )

            if create_response.status_code in [200, 201]:
                contact_id = create_response.json().get('id')
                logging.info(f"Created new vendor contact: {vendor_name} - ID: {contact_id}")
                return contact_id
            else:
                logging.warning(f"Failed to create vendor contact {vendor_name}: {create_response.status_code}")
                return None

        except Exception as e:
            logging.warning(f"Error handling vendor contact {vendor_name}: {str(e)}")
            return None

    def upload_to_lexoffice(self, filepath):
        """Upload invoice to Lexoffice with metadata for transaction matching"""
        if not self.api_key:
            logging.warning(f"No API key provided - simulating upload for {os.path.basename(filepath)}")
            return True

        headers = {
            'Authorization': f'Bearer {self.api_key}',
            'Accept': 'application/json',
            'Content-Type': 'application/json'
        }

        try:
            import time
            time.sleep(1)

            filename = os.path.basename(filepath)
            metadata = self.extract_metadata_from_filename(filename)

            if not metadata.get('vendor') or not metadata.get('totalGrossAmount'):
                pdf_metadata = self.extract_metadata_from_pdf(filepath)
                for key, value in pdf_metadata.items():
                    if key not in metadata or not metadata[key]:
                        metadata[key] = value

            if metadata:
                logging.info(f"Extracted metadata: {json.dumps(metadata, indent=2)}")

            contact_id = None
            if metadata.get('vendor'):
                contact_id = self.find_or_create_vendor_contact(metadata['vendor'])

            pdf_text = ""
            try:
                import PyPDF2
                with open(filepath, 'rb') as file:
                    pdf_reader = PyPDF2.PdfReader(file)
                    for page in pdf_reader.pages:
                        pdf_text += page.extract_text()
            except:
                pass

            total_gross = metadata.get('totalGrossAmount', 0.0)

            if metadata.get('vendor') == 'Google' and 'reverse-charge' in pdf_text.lower():
                total_tax = 0.0
            else:
                total_tax = round(total_gross - (total_gross / 1.19), 2) if total_gross > 0 else 0.0

            voucher_data = {
                "type": "purchaseinvoice",
                "voucherDate": metadata.get('voucherDate', datetime.now().strftime('%Y-%m-%d')),
                "taxType": "gross",
                "useCollectiveContact": contact_id is None
            }

            if contact_id:
                voucher_data["contactId"] = contact_id

            if total_gross > 0:
                voucher_data["totalGrossAmount"] = total_gross
                voucher_data["totalTaxAmount"] = total_tax

                category_id = "16d04a28-fd91-11e1-a21f-0800200c9a66"

                voucher_data["voucherItems"] = [{
                    "amount": total_gross,
                    "taxAmount": total_tax,
                    "taxRatePercent": 0 if total_tax == 0 else 19,
                    "categoryId": category_id
                }]

                logging.info(f"Amount: {total_gross} EUR (tax: {total_tax} EUR)")
            else:
                voucher_data["voucherStatus"] = "unchecked"

            if metadata.get('voucherNumber'):
                voucher_data['voucherNumber'] = metadata['voucherNumber']

            # Add payment/matching metadata
            if metadata.get('dueDate'):
                voucher_data['dueDate'] = metadata['dueDate']
                logging.info(f"Added due date: {metadata['dueDate']}")

            remark_parts = [f"Imported: {filename}"]
            if metadata.get('vendor') and not contact_id:
                remark_parts.append(f"Vendor: {metadata['vendor']}")
            if metadata.get('paymentIBAN'):
                remark_parts.append(f"IBAN: {metadata['paymentIBAN']}")
            voucher_data['remark'] = " | ".join(remark_parts)

            logging.info(f"Creating voucher: {json.dumps(voucher_data, indent=2)}")

            voucher_response = requests.post(
                f'{self.base_url}/vouchers',
                headers=headers,
                json=voucher_data,
                timeout=30
            )

            if voucher_response.status_code not in [200, 201]:
                logging.error(f"Voucher creation failed {voucher_response.status_code}: {voucher_response.text}")
                return None

            voucher_result = voucher_response.json()
            voucher_id = voucher_result.get('id')

            if not voucher_id:
                logging.error(f"No voucher ID returned")
                return None

            logging.info(f"Voucher created: {voucher_id}")

            # Upload file
            with open(filepath, 'rb') as pdf_file:
                files = {'file': (filename, pdf_file, 'application/pdf')}
                file_headers = {
                    'Authorization': f'Bearer {self.api_key}',
                    'Accept': 'application/json'
                }

                file_response = requests.post(
                    f'{self.base_url}/vouchers/{voucher_id}/files',
                    headers=file_headers,
                    files=files,
                    timeout=30
                )

                if file_response.status_code in [200, 201, 202]:
                    logging.info(f"File uploaded to voucher {voucher_id}")
                    return voucher_id
                else:
                    logging.warning(f"File upload failed {file_response.status_code}: {file_response.text}")
                    return voucher_id

        except requests.exceptions.RequestException as e:
            logging.error(f"Network error: {str(e)}")
            return None
        except Exception as e:
            logging.error(f"Unexpected error: {str(e)}")
            return None

    def move_to_processed(self, filepath):
        filename = os.path.basename(filepath)
        destination = os.path.join(self.folders['processed'], filename)

        counter = 1
        while os.path.exists(destination):
            name, ext = os.path.splitext(filename)
            destination = os.path.join(self.folders['processed'], f"{name}_{counter}{ext}")
            counter += 1

        shutil.move(filepath, destination)
        return destination

    def mark_as_processed(self, filepath, voucher_id=None):
        file_hash = self.get_file_hash(filepath)
        if file_hash:
            self.processed_hashes[file_hash] = {
                'filename': os.path.basename(filepath),
                'processed_date': datetime.now().isoformat(),
                'voucher_id': voucher_id
            }

    def process_all_files(self):
        drop_folder = self.folders['drop']

        if not os.path.exists(drop_folder):
            logging.info(f"Creating drop folder: {drop_folder}")
            os.makedirs(drop_folder)
            logging.info("Add PDF invoices to 'drop_here' folder and run again.")
            return

        pdf_files = [f for f in os.listdir(drop_folder) if f.lower().endswith('.pdf')]

        if not pdf_files:
            logging.info("No PDF files found in drop_here folder.")
            return

        logging.info(f"Found {len(pdf_files)} PDF files to process")
        logging.info("=" * 50)

        processed_count = 0
        duplicate_count = 0
        error_count = 0

        for filename in pdf_files:
            filepath = os.path.join(drop_folder, filename)

            try:
                if self.is_duplicate(filepath):
                    logging.info(f"SKIPPED: {filename} - Already processed")
                    os.remove(filepath)
                    duplicate_count += 1
                    continue

                voucher_id = self.upload_to_lexoffice(filepath)

                if voucher_id:
                    logging.info(f"SUCCESS: {filename} - Voucher ID: {voucher_id}")
                    self.mark_as_processed(filepath, voucher_id)
                    self.move_to_processed(filepath)
                    processed_count += 1
                else:
                    logging.error(f"FAILED: {filename} - Upload failed")
                    error_count += 1

            except Exception as e:
                logging.error(f"ERROR: {filename} - {str(e)}")
                error_count += 1

        self.save_tracking()

        logging.info("=" * 50)
        logging.info("PROCESSING COMPLETE")
        logging.info(f"Processed: {processed_count}")
        logging.info(f"Duplicates skipped: {duplicate_count}")
        logging.info(f"Errors: {error_count}")
        logging.info(f"Total: {processed_count + duplicate_count + error_count}")

def main():
    LEXOFFICE_API_KEY = os.environ.get('LEXOFFICE_API_KEY')

    if not LEXOFFICE_API_KEY:
        print("=" * 60)
        print("WARNING: No Lexoffice API key!")
        print("Set LEXOFFICE_API_KEY environment variable.")
        print("Running in simulation mode.")
        print("=" * 60)

    processor = InvoiceProcessor(api_key=LEXOFFICE_API_KEY)
    processor.process_all_files()

if __name__ == "__main__":
    main()
