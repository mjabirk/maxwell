/** @odoo-module **/

import { t, useProps } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useAutoresize } from "@web/core/utils/autoresize";
import {
    DateTimeField,
    dateTimeField,
    dateTimeFieldProps,
} from "@web/views/fields/datetime/datetime_field";

export class DynamicMinDateTimeField extends DateTimeField {
    props = useProps({
        ...dateTimeFieldProps,
        minDateField: t.string().optional(),
    });

    getPickerProps() {
        const pickerProps = super.getPickerProps();
        if (this.props.minDateField) {
            const minVal = this.props.record.data[this.props.minDateField];
            if (minVal && minVal.isValid) {
                pickerProps.minDate = minVal.startOf("day");
            }
        }
        return pickerProps;
    }
}

export class ListDynamicMinDateTimeField extends DynamicMinDateTimeField {
    setup() {
        super.setup();
        useAutoresize(this.startDateRef, { ignoreIfEmpty: true });
    }
}

export const dynamicMinDateTimeField = {
    ...dateTimeField,
    component: DynamicMinDateTimeField,
    displayName: _t("Date & Time with Dynamic Minimum"),
    supportedTypes: ["datetime"],
    supportedOptions: [
        ...dateTimeField.supportedOptions,
        {
            label: _t("Minimum Date Field"),
            name: "min_date_field",
            type: "field",
            availableTypes: ["datetime"],
            help: _t("Reference another datetime field to restrict selectable dates to that day or later."),
        },
    ],
    fieldDependencies: (args) => {
        const deps = dateTimeField.fieldDependencies(args);
        if (args.options.min_date_field) {
            deps.push({
                name: args.options.min_date_field,
                type: "datetime",
                readonly: false,
            });
        }
        return deps;
    },
    extractProps: (fieldInfo, dynamicInfo) => ({
        ...dateTimeField.extractProps(fieldInfo, dynamicInfo),
        minDateField: fieldInfo.options.min_date_field,
    }),
};

export const listDynamicMinDateTimeField = {
    ...dynamicMinDateTimeField,
    component: ListDynamicMinDateTimeField,
};

registry
    .category("fields")
    .add("datetime_dynamic_min", dynamicMinDateTimeField)
    .add("list.datetime_dynamic_min", listDynamicMinDateTimeField);
