/**
 * LOYALTY SERVICE - NODE.JS IMPLEMENTATION
 * High-performance loyalty point management
 * Optimized for PgPool load balancing
 */

const { Pool } = require('pg');

class LoyaltyService {
    constructor() {
        // WRITE pool - connects to PgPool (routes to PRIMARY)
        this.writePool = new Pool({
            host: process.env.PGPOOL_HOST || 'pgpool-1',
            port: parseInt(process.env.PGPOOL_PORT) || 5432,
            database: process.env.POSTGRES_DB || 'loyalty',
            user: process.env.APP_READWRITE_USER || 'app_readwrite',
            password: process.env.APP_READWRITE_PASSWORD,
            max: 20,
            idleTimeoutMillis: 30000,
            connectionTimeoutMillis: 5000,
            application_name: 'loyalty-write'
        });

        // READ pool - connects to PgPool (routes to STANDBYS)
        this.readPool = new Pool({
            host: process.env.PGPOOL_HOST || 'pgpool-1',
            port: parseInt(process.env.PGPOOL_PORT) || 5432,
            database: process.env.POSTGRES_DB || 'loyalty',
            user: process.env.APP_READONLY_USER || 'app_readonly',
            password: process.env.APP_READONLY_PASSWORD,
            max: 50, // More read connections
            idleTimeoutMillis: 30000,
            connectionTimeoutMillis: 5000,
            application_name: 'loyalty-read'
        });
    }

    /**
     * EARN POINTS
     * Write operation - goes to PRIMARY
     */
    async earnPoints({
        customerId,
        points,
        orderId,
        referenceId = null,
        expiryMonths = 12,
        description = '',
        metadata = {}
    }) {
        const client = await this.writePool.connect();
        try {
            await client.query('BEGIN');

            const result = await client.query(`
                SELECT process_point_transaction(
                    p_customer_id := $1,
                    p_transaction_type := 'EARN',
                    p_points := $2,
                    p_order_id := $3,
                    p_reference_id := $4,
                    p_expires_at := NOW() + INTERVAL '${expiryMonths} months',
                    p_description := $5,
                    p_metadata := $6::jsonb,
                    p_processed_by := $7
                ) as transaction_id
            `, [
                customerId,
                points,
                orderId,
                referenceId,
                description,
                JSON.stringify(metadata),
                'API'
            ]);

            await client.query('COMMIT');

            return {
                success: true,
                transactionId: result.rows[0].transaction_id,
                points: points,
                customerId: customerId
            };
        } catch (error) {
            await client.query('ROLLBACK');
            console.error('Error earning points:', error);
            throw error;
        } finally {
            client.release();
        }
    }

    /**
     * BURN POINTS (Redeem)
     * Write operation - goes to PRIMARY
     */
    async burnPoints({
        customerId,
        points,
        orderId,
        referenceId = null,
        description = '',
        metadata = {}
    }) {
        const client = await this.writePool.connect();
        try {
            await client.query('BEGIN');

            // Check balance first
            const balanceCheck = await client.query(
                'SELECT current_points FROM customers WHERE customer_id = $1 FOR UPDATE',
                [customerId]
            );

            if (!balanceCheck.rows.length) {
                throw new Error('Customer not found');
            }

            const currentBalance = parseInt(balanceCheck.rows[0].current_points);
            if (currentBalance < points) {
                throw new Error(`Insufficient points. Available: ${currentBalance}, Required: ${points}`);
            }

            const result = await client.query(`
                SELECT process_point_transaction(
                    p_customer_id := $1,
                    p_transaction_type := 'BURN',
                    p_points := $2,
                    p_order_id := $3,
                    p_reference_id := $4,
                    p_expires_at := NULL,
                    p_description := $5,
                    p_metadata := $6::jsonb,
                    p_processed_by := $7
                ) as transaction_id
            `, [
                customerId,
                -points, // Negative for burn
                orderId,
                referenceId,
                description,
                JSON.stringify(metadata),
                'API'
            ]);

            await client.query('COMMIT');

            return {
                success: true,
                transactionId: result.rows[0].transaction_id,
                pointsBurned: points,
                customerId: customerId
            };
        } catch (error) {
            await client.query('ROLLBACK');
            console.error('Error burning points:', error);
            throw error;
        } finally {
            client.release();
        }
    }

    /**
     * REFUND POINTS
     * Write operation - goes to PRIMARY
     */
    async refundPoints({
        customerId,
        points,
        originalOrderId,
        referenceId = null,
        description = '',
        metadata = {}
    }) {
        const client = await this.writePool.connect();
        try {
            await client.query('BEGIN');

            const result = await client.query(`
                SELECT process_point_transaction(
                    p_customer_id := $1,
                    p_transaction_type := 'REFUND',
                    p_points := $2,
                    p_order_id := $3,
                    p_reference_id := $4,
                    p_expires_at := NOW() + INTERVAL '12 months',
                    p_description := $5,
                    p_metadata := $6::jsonb,
                    p_processed_by := $7
                ) as transaction_id
            `, [
                customerId,
                points, // Positive for refund
                originalOrderId,
                referenceId,
                description,
                JSON.stringify(metadata),
                'API'
            ]);

            await client.query('COMMIT');

            return {
                success: true,
                transactionId: result.rows[0].transaction_id,
                pointsRefunded: points,
                customerId: customerId
            };
        } catch (error) {
            await client.query('ROLLBACK');
            console.error('Error refunding points:', error);
            throw error;
        } finally {
            client.release();
        }
    }

    /**
     * GET CUSTOMER BALANCE
     * Read operation - goes to STANDBY
     */
    async getBalance(customerId) {
        try {
            const result = await this.readPool.query(`
                SELECT 
                    customer_id,
                    external_id,
                    full_name,
                    current_points,
                    lifetime_points,
                    points_to_expire_30d,
                    last_activity_at
                FROM customers
                WHERE customer_id = $1
            `, [customerId]);

            if (!result.rows.length) {
                throw new Error('Customer not found');
            }

            return result.rows[0];
        } catch (error) {
            console.error('Error getting balance:', error);
            throw error;
        }
    }

    /**
     * GET TRANSACTION HISTORY
     * Read operation - goes to STANDBY
     */
    async getTransactionHistory(customerId, limit = 50, offset = 0) {
        try {
            const result = await this.readPool.query(`
                SELECT 
                    transaction_id,
                    transaction_type,
                    points,
                    balance_after,
                    order_id,
                    reference_id,
                    expires_at,
                    description,
                    created_at
                FROM point_transactions
                WHERE customer_id = $1
                ORDER BY created_at DESC
                LIMIT $2 OFFSET $3
            `, [customerId, limit, offset]);

            return result.rows;
        } catch (error) {
            console.error('Error getting transaction history:', error);
            throw error;
        }
    }

    /**
     * GET POINTS EXPIRING SOON
     * Read operation - goes to STANDBY
     */
    async getPointsExpiringSoon(customerId, days = 30) {
        try {
            const result = await this.readPool.query(`
                SELECT 
                    customer_id,
                    expiry_date,
                    points_to_expire
                FROM mv_points_expiring_soon
                WHERE customer_id = $1
                    AND expiry_date <= CURRENT_DATE + INTERVAL '${days} days'
                ORDER BY expiry_date ASC
            `, [customerId]);

            return result.rows;
        } catch (error) {
            console.error('Error getting expiring points:', error);
            throw error;
        }
    }

    /**
     * ISSUE VOUCHER
     * Write operation - goes to PRIMARY
     */
    async issueVoucher({
        templateId,
        customerId,
        voucherCode = null,
        validFrom = new Date(),
        validUntil,
        issuedBy = 'SYSTEM'
    }) {
        const client = await this.writePool.connect();
        try {
            await client.query('BEGIN');

            // Generate voucher code if not provided
            const code = voucherCode || `VOUCH-${Date.now()}-${Math.random().toString(36).substr(2, 9)}`.toUpperCase();

            const result = await client.query(`
                INSERT INTO customer_vouchers (
                    template_id, customer_id, voucher_code,
                    valid_from, valid_until, issued_by
                ) VALUES ($1, $2, $3, $4, $5, $6)
                RETURNING voucher_id, voucher_code, status
            `, [templateId, customerId, code, validFrom, validUntil, issuedBy]);

            // Update template issued count
            await client.query(
                'UPDATE voucher_templates SET issued_count = issued_count + 1 WHERE template_id = $1',
                [templateId]
            );

            await client.query('COMMIT');

            return result.rows[0];
        } catch (error) {
            await client.query('ROLLBACK');
            console.error('Error issuing voucher:', error);
            throw error;
        } finally {
            client.release();
        }
    }

    /**
     * USE VOUCHER
     * Write operation - goes to PRIMARY
     */
    async useVoucher(voucherCode, orderId) {
        const client = await this.writePool.connect();
        try {
            await client.query('BEGIN');

            const result = await client.query(`
                UPDATE customer_vouchers
                SET 
                    status = 'USED',
                    used_at = NOW(),
                    used_in_order_id = $2
                WHERE voucher_code = $1
                    AND status = 'ACTIVE'
                    AND valid_from <= NOW()
                    AND valid_until >= NOW()
                RETURNING voucher_id, template_id, customer_id
            `, [voucherCode, orderId]);

            if (!result.rows.length) {
                throw new Error('Voucher not found, expired, or already used');
            }

            await client.query('COMMIT');

            return result.rows[0];
        } catch (error) {
            await client.query('ROLLBACK');
            console.error('Error using voucher:', error);
            throw error;
        } finally {
            client.release();
        }
    }

    /**
     * BULK PROCESS TRANSACTIONS
     * High-performance batch processing
     */
    async bulkEarnPoints(transactions) {
        const client = await this.writePool.connect();
        const results = [];

        try {
            await client.query('BEGIN');

            for (const tx of transactions) {
                const result = await client.query(`
                    SELECT process_point_transaction(
                        p_customer_id := $1,
                        p_transaction_type := 'EARN',
                        p_points := $2,
                        p_order_id := $3,
                        p_reference_id := $4,
                        p_expires_at := NOW() + INTERVAL '12 months',
                        p_description := $5,
                        p_metadata := $6::jsonb,
                        p_processed_by := 'BATCH'
                    ) as transaction_id
                `, [
                    tx.customerId,
                    tx.points,
                    tx.orderId,
                    tx.referenceId || null,
                    tx.description || '',
                    JSON.stringify(tx.metadata || {})
                ]);

                results.push({
                    customerId: tx.customerId,
                    transactionId: result.rows[0].transaction_id,
                    success: true
                });
            }

            await client.query('COMMIT');

            return {
                success: true,
                processed: results.length,
                results: results
            };
        } catch (error) {
            await client.query('ROLLBACK');
            console.error('Error in bulk processing:', error);
            throw error;
        } finally {
            client.release();
        }
    }

    /**
     * Close all pools
     */
    async close() {
        await this.writePool.end();
        await this.readPool.end();
    }
}

// ============================================================================
// USAGE EXAMPLES
// ============================================================================

async function exampleUsage() {
    const loyalty = new LoyaltyService();

    try {
        // Earn points from a purchase
        const earnResult = await loyalty.earnPoints({
            customerId: 12345,
            points: 1000,
            orderId: 'ORDER-2025-001',
            description: 'Purchase at Store ABC',
            metadata: {
                storeId: 'STORE-001',
                amount: 1000000,
                campaignId: 'DOUBLE-POINTS'
            }
        });
        console.log('Earned points:', earnResult);

        // Check balance (reads from standby)
        const balance = await loyalty.getBalance(12345);
        console.log('Current balance:', balance.current_points);

        // Burn points for redemption
        const burnResult = await loyalty.burnPoints({
            customerId: 12345,
            points: 500,
            orderId: 'REDEEM-2025-001',
            description: 'Redeemed for gift card'
        });
        console.log('Burned points:', burnResult);

        // Get transaction history
        const history = await loyalty.getTransactionHistory(12345, 10);
        console.log('Recent transactions:', history);

        // Get points expiring soon
        const expiring = await loyalty.getPointsExpiringSoon(12345);
        console.log('Points expiring soon:', expiring);

    } finally {
        await loyalty.close();
    }
}

module.exports = LoyaltyService;

// Run example if executed directly
if (require.main === module) {
    exampleUsage().catch(console.error);
}
